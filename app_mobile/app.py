"""
Smart Parking API v3.1
- Véhicules enrichis avec place actuelle + statut depuis DB
- Plaques marocaines correctes (UTF-8)
- Sortie libère automatiquement la place
"""

import base64
import os
import jwt
import json

from flask import Flask, jsonify, request, g

import hmac
import hashlib
import secrets
import math
from werkzeug.security import generate_password_hash, check_password_hash

from flask_cors import CORS
import pymysql

from datetime import datetime, timedelta, timezone

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from rsa_key_manager import (
    get_public_key_parameters,
    load_or_generate_keys,
)

# =========================================================
# SECURITY - AES-256-GCM / RSA-OAEP-SHA256
# =========================================================

def decrypt_secure_payload(data, return_key=False):
    """
    Déchiffre un message :
    1. RSA-OAEP-SHA256 pour récupérer la clé AES.
    2. AES-256-GCM pour déchiffrer et authentifier le contenu.
    """

    if not isinstance(data, dict):
        raise ValueError("Format du message invalide.")

    required_fields = (
        "encrypted_key",
        "nonce",
        "ciphertext",
        "mac",
    )

    if not all(field in data for field in required_fields):
        raise ValueError("Champs cryptographiques manquants.")

    try:
        encrypted_key = base64.b64decode(
            data["encrypted_key"],
            validate=True,
        )
        nonce = base64.b64decode(data["nonce"], validate=True)
        ciphertext = base64.b64decode(data["ciphertext"], validate=True)
        mac = base64.b64decode(data["mac"], validate=True)

        if len(nonce) != 12:
            raise ValueError("Nonce AES-GCM invalide.")

        if len(mac) != 16:
            raise ValueError("Tag AES-GCM invalide.")

        private_key, _ = load_or_generate_keys()

        aes_key = private_key.decrypt(
            encrypted_key,
            padding.OAEP(
                mgf=padding.MGF1(algorithm=hashes.SHA256()),
                algorithm=hashes.SHA256(),
                label=None,
            ),
        )

        if len(aes_key) != 32:
            raise ValueError("La clé AES doit contenir 32 octets.")

        clear_bytes = AESGCM(aes_key).decrypt(
            nonce,
            ciphertext + mac,
            None,
        )

        plaintext = clear_bytes.decode("utf-8")

        if return_key:
            return plaintext, aes_key

        return plaintext

    except (InvalidTag, ValueError, TypeError) as error:
        raise ValueError("Message chiffré invalide ou altéré.") from error

app = Flask(__name__)
CORS(app)

# =========================================================
# CHIFFREMENT AUTOMATIQUE DES ROUTES SENSIBLES
# AES-256-GCM + RSA-OAEP-SHA256
# =========================================================

def is_secure_api_route():
    """Détermine les routes dont les échanges doivent être chiffrés."""

    method = request.method
    path = request.path

    secure_routes = {
        ("POST", "/api/auth/login"),
        ("POST", "/api/auth/register"),
        ("POST", "/api/admin/users"),
        ("POST", "/api/reservation"),
        ("POST", "/api/mes-vehicules"),
        ("POST", "/api/payment/process"),
    }

    if (method, path) in secure_routes:
        return True

    # Annulation d'une réservation
    if method == "POST" and path.startswith("/api/reservation/"):
        return path.endswith("/annuler")

    # Résolution d'une alerte administrateur
    if method == "PUT" and path.startswith("/api/admin/alertes/"):
        return path.endswith("/resoudre")

    # Confirmation d'un paiement parking
    if method == "PUT" and path.startswith("/api/admin/paiements/"):
        return path.endswith("/confirmer")

    return False


@app.before_request
def decrypt_incoming_request():
    """Déchiffre automatiquement les requêtes des routes protégées."""

    if request.method == "OPTIONS":
        return None

    if not is_secure_api_route():
        return None

    encrypted_data = request.get_json(silent=True)

    try:
        plaintext, aes_key = decrypt_secure_payload(
            encrypted_data,
            return_key=True
        )

        clear_data = json.loads(plaintext)

        if not isinstance(clear_data, dict):
            raise ValueError("Le contenu déchiffré doit être un objet JSON.")

        g.secure_request_data = clear_data
        g.secure_aes_key = aes_key
        g.secure_request = True
        app.logger.info(
             "[SECURITE] Requete dechiffree avec succes (AES-256-GCM)."
        )

    except (ValueError, TypeError, json.JSONDecodeError):
        return jsonify({
            "success": False,
            "error": "Requête chiffrée invalide."
        }), 400

    return None


def get_request_data():
    """Retourne les données déchiffrées ou le JSON classique."""

    if getattr(g, "secure_request", False):
        return g.secure_request_data

    return request.get_json(silent=True) or {}



@app.after_request
def encrypt_outgoing_response(response):
    """Chiffre les réponses JSON avec la clé AES de la requête."""

    aes_key = getattr(g, "secure_aes_key", None)

    if aes_key is None:
        return response

    def fail_closed():
        app.logger.error(
            "Réponse sécurisée non transmise : échec du chiffrement."
        )
        response.set_data(b"")
        response.status_code = 500
        response.headers.pop("Content-Type", None)
        response.headers["Cache-Control"] = "no-store"
        return response

    if not response.is_json:
        return fail_closed()

    try:
        clear_response = response.get_json()

        clear_bytes = json.dumps(
            clear_response,
            ensure_ascii=False
        ).encode("utf-8")

        nonce = os.urandom(12)

        encrypted = AESGCM(aes_key).encrypt(
            nonce,
            clear_bytes,
            None
        )

        ciphertext = encrypted[:-16]
        mac = encrypted[-16:]

        encrypted_response = {
            "encrypted": True,
            "algorithm": "AES-256-GCM",
            "nonce": base64.b64encode(nonce).decode("utf-8"),
            "ciphertext": base64.b64encode(ciphertext).decode("utf-8"),
            "mac": base64.b64encode(mac).decode("utf-8"),
        }

        new_response = jsonify(encrypted_response)
        new_response.status_code = response.status_code
        new_response.headers["Cache-Control"] = "no-store"
        app.logger.info(
            "[SECURITE] Reponse chiffree avec succes (AES-256-GCM)."
        )

        return new_response

    except Exception:
        app.logger.exception(
            "Erreur lors du chiffrement de la réponse sécurisée."
        )
        return fail_closed()


# =========================================================
# SECURITY - JWT CONFIGURATION
# =========================================================

JWT_SECRET = os.environ.get("JWT_SECRET")

if not JWT_SECRET:
    raise RuntimeError("La variable d'environnement JWT_SECRET est absente.")

JWT_ALGORITHM = "HS256"
JWT_EXPIRATION_HOURS = 2

DB_CONFIG = {
    'host': 'localhost',
    'user': 'parking_user',
    'password': 'parking123',
    'database': 'smart_parking',
    'cursorclass': pymysql.cursors.DictCursor,
    'charset': 'utf8mb4',       # ← Fix plaques arabes
}

def get_db():
    return pymysql.connect(**DB_CONFIG)

# =========================================================
# AUTHENTIFICATION - PROFIL UTILISATEUR ET JWT
# =========================================================

def build_user_payload(user):
    """Construit un profil utilisateur sans exposer le mot de passe."""

    if not user:
        return None

    return {
        "id": int(user["id"]),
        "nom": str(user.get("nom") or ""),
        "email": str(user.get("email") or ""),
        "role": str(user.get("role") or "")
    }


def get_current_user_from_token():
    """Vérifie le JWT et récupère l'utilisateur correspondant en DB."""

    authorization = request.headers.get("Authorization", "").strip()

    if not authorization:
        return None

    parts = authorization.split()

    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None

    token = parts[1]

    try:
        payload = jwt.decode(
            token,
            JWT_SECRET,
            algorithms=[JWT_ALGORITHM]
        )

        user_id = payload.get("sub")

        if not user_id:
            return None

        db = get_db()

        try:
            with db.cursor() as cursor:
                cursor.execute(
                    "SELECT * FROM users WHERE id = %s LIMIT 1",
                    (user_id,)
                )
                user = cursor.fetchone()

            return user

        finally:
            db.close()

    except (jwt.ExpiredSignatureError, jwt.InvalidTokenError, TypeError, ValueError):
        return None

    except Exception:
        app.logger.exception(
            "[AUTH] Erreur lors de la récupération de l'utilisateur connecté."
        )
        return None



def expirer_reservations(cursor):
    """
    Expire les réservations dépassées avec l'heure MySQL.
    Ne libère jamais une place occupée ou protégée par une autre réservation.
    """
    cursor.execute("""
        SELECT id, emplacement
        FROM reservations
        WHERE statut = 'confirmée'
          AND date_fin IS NOT NULL
          AND date_fin < NOW()
        FOR UPDATE
    """)
    expired = cursor.fetchall()

    for reservation in expired:
        cursor.execute("""
            UPDATE reservations
            SET statut = 'expirée'
            WHERE id = %s AND statut = 'confirmée'
        """, (reservation["id"],))

        numero = reservation.get("emplacement")
        if not numero:
            continue

        cursor.execute("""
            SELECT id, statut
            FROM parking_spots
            WHERE numero = %s
            FOR UPDATE
        """, (numero,))
        spot = cursor.fetchone()

        if not spot or spot["statut"] != "Réservée":
            continue

        cursor.execute("""
            SELECT COUNT(*) AS total
            FROM stationnements
            WHERE parking_spot_id = %s
              AND sortie IS NULL
        """, (spot["id"],))
        active = cursor.fetchone()["total"]

        cursor.execute("""
            SELECT COUNT(*) AS total
            FROM reservations
            WHERE emplacement = %s
              AND id <> %s
              AND statut = 'confirmée'
              AND date_fin >= NOW()
        """, (numero, reservation["id"]))
        protected = cursor.fetchone()["total"]

        if active == 0 and protected == 0:
            cursor.execute("""
                UPDATE parking_spots
                SET statut = 'Libre'
                WHERE id = %s AND statut = 'Réservée'
            """, (spot["id"],))

    return len(expired)

# =========================================================
# ROOT
# =========================================================
@app.route("/")
def accueil():
    return jsonify({"message": "Smart Parking API", "version": "3.1.0"})


# =========================================================
# SECURITY - PUBLIC RSA KEY
# =========================================================
@app.route("/api/security/public-key", methods=["GET"])
def get_rsa_public_key():
    return jsonify({
        "success": True,
        "public_key": get_public_key_parameters()
    })
# =========================================================
# SECURITY - TEST DE DECHIFFREMENT
# =========================================================
@app.route("/api/security/decrypt-test", methods=["POST"])
def decrypt_test():
    data = request.get_json(silent=True)

    try:
        plaintext = decrypt_secure_payload(data)

        return jsonify({
            "success": True,
            "message": "Déchiffrement AES-256-GCM réussi",
            "decrypted_data": plaintext
        })

    except ValueError as error:
        return jsonify({
            "success": False,
            "error": str(error)
        }), 400

# =========================================================
# AUTH
# =========================================================

def verify_and_upgrade_password(user, password, cursor):
    """
    Vérifie le mot de passe et met à niveau son hachage
    si l'algorithme utilisé n'est plus celui par défaut.
    """
    if not isinstance(password, str):
        return False

    if not isinstance(user, dict):
        return False

    stored_hash = user.get("password")

    if not isinstance(stored_hash, str) or not stored_hash:
        return False

    try:
        valid = check_password_hash(stored_hash, password)
    except (ValueError, TypeError):
        return False

    if not valid:
        return False

    current_hash = generate_password_hash(password)
    old_method = stored_hash.split("$", 1)[0]
    new_method = current_hash.split("$", 1)[0]

    if old_method != new_method:
        cursor.execute(
            "UPDATE users SET password=%s WHERE id=%s",
            (current_hash, user["id"])
        )
        user["password"] = current_hash

    return True


@app.route("/api/auth/login", methods=["POST"])
def login():
    data = get_request_data()

    email = data.get("email", "").strip().lower()
    password = data.get("password", "")

    if not email or not password:
        return jsonify({
            "success": False,
            "error": "Email et mot de passe obligatoires"
        }), 400

    db = get_db()

    try:
        with db.cursor() as cursor:
            cursor.execute(
                "SELECT * FROM users WHERE email=%s",
                (email,)
            )
            user = cursor.fetchone()

            if not user or not verify_and_upgrade_password(
                user, password, cursor
            ):
                return jsonify({
                    "success": False,
                    "error": "Email ou mot de passe incorrect"
                }), 401

            db.commit()

            now = datetime.now(timezone.utc)

            token = jwt.encode(
                {
                    "sub": str(user["id"]),
                    "role": user["role"],
                    "iat": now,
                    "exp": now + timedelta(hours=JWT_EXPIRATION_HOURS),
                },
                JWT_SECRET,
                algorithm=JWT_ALGORITHM,
            )

            return jsonify({
                "success": True,
                "token": token,
                "user_id": user["id"],
                "user": build_user_payload(user),
            })

    finally:
        db.close()



@app.route("/api/auth/register", methods=["POST"])
def register():
    data = get_request_data()

    email = data.get("email", "").strip().lower()
    nom = data.get("nom", "Utilisateur").strip()
    prenom = data.get("prenom", "").strip()
    telephone = data.get("telephone", "").strip()
    password = data.get("password", "")

    if not isinstance(password, str):
        return jsonify({
            "success": False,
            "error": "Mot de passe invalide"
        }), 400

    if not email or not password:
        return jsonify({
            "success": False,
            "error": "Email et mot de passe requis"
        }), 400

    if len(password) < 8:
        return jsonify({
            "success": False,
            "error": "Le mot de passe doit contenir au moins 8 caractères"
        }), 400

    password_hash = generate_password_hash(password)

    db = get_db()

    try:
        with db.cursor() as cursor:
            cursor.execute(
                "SELECT id FROM users WHERE email=%s",
                (email,)
            )

            if cursor.fetchone():
                return jsonify({
                    "success": False,
                    "error": "Cet email existe déjà"
                }), 409

            cursor.execute(
                """
                INSERT INTO users
                (nom, prenom, email, password, telephone, role)
                VALUES (%s, %s, %s, %s, %s, 'client')
                """,
                (nom, prenom, email, password_hash, telephone)
            )

            new_id = cursor.lastrowid

        db.commit()

        return jsonify({
            "success": True,
            "user_id": new_id,
            "message": "Inscription réussie"
        }), 201

    finally:
        db.close()


@app.route("/api/auth/me", methods=["GET"])
def me():
    user = get_current_user_from_token()
    if not user:
        return jsonify({"success": False, "error": "Non authentifié"}), 401
    return jsonify({"success": True, "user": build_user_payload(user)})

@app.route("/api/auth/logout", methods=["POST"])
def logout():
    return jsonify({"success": True, "message": "Déconnexion réussie"})

# =========================================================
# GENERAL PARKING
# =========================================================
@app.route("/api/parking/statut", methods=["GET"])

def statut():
    db = get_db()
    try:
        with db.cursor() as cursor:
            expirer_reservations(cursor)
            db.commit()

            cursor.execute("SELECT COUNT(*) AS total FROM parking_spots")
            total = cursor.fetchone()["total"]

            cursor.execute("SELECT COUNT(*) AS c FROM parking_spots WHERE statut='Libre'")
            libres = cursor.fetchone()["c"]

            cursor.execute("SELECT COUNT(*) AS c FROM parking_spots WHERE statut='Occupée'")
            occupes = cursor.fetchone()["c"]

            cursor.execute("SELECT COUNT(*) AS c FROM parking_spots WHERE statut='Réservée'")
            reservees = cursor.fetchone()["c"]

        taux = (occupes / total * 100) if total > 0 else 0.0

        return jsonify({
            "places_libres": libres,
            "places_occupees": occupes,
            "places_reservees": reservees,
            "total_places": total,
            "taux_occupation": round(taux, 2),
            "entrees_jour": 42,
            "ca_jour": 1250
        })
    finally:
        db.close()

@app.route("/api/parking/statut-par-niveau", methods=["GET"])

def get_statut_par_niveau():
    db = get_db()
    try:
        with db.cursor() as cursor:
            expirer_reservations(cursor)
            db.commit()

            cursor.execute("""
                SELECT niveau, statut, COUNT(*) AS count
                FROM parking_spots
                GROUP BY niveau, statut
            """)
            rows = cursor.fetchall()

        niveaux = {}
        for r in rows:
            n = r["niveau"]
            if n not in niveaux:
                niveaux[n] = {
                    "niveau": n,
                    "libelle": "Rez-de-chaussée" if n == 0 else f"étage {n}",
                    "libres": 0,
                    "occupes": 0,
                    "reservees": 0,
                    "total": 0,
                    "type": "standard"
                }

            niveaux[n]["total"] += r["count"]

            if r["statut"] == "Libre":
                niveaux[n]["libres"] += r["count"]
            elif r["statut"] == "Occupée":
                niveaux[n]["occupes"] += r["count"]
            elif r["statut"] == "Réservée":
                niveaux[n]["reservees"] += r["count"]

        return jsonify([niveaux[k] for k in sorted(niveaux.keys())])
    finally:
        db.close()

# =========================================================
# ADMIN DASHBOARD
# =========================================================
@app.route("/api/admin/dashboard", methods=["GET"])
def admin_dashboard():
    current_user = get_current_user_from_token()

    if not current_user:
        return jsonify({
            "success": False,
            "error": "Non authentifié"
        }), 401

    if current_user.get("role") != "admin":
        return jsonify({
            "success": False,
            "error": "Accès réservé aux administrateurs"
        }), 403

    db = get_db()
    try:
        with db.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) as c FROM parking_spots")
            total = cursor.fetchone()["c"]
            cursor.execute("SELECT COUNT(*) as c FROM parking_spots WHERE statut='Libre'")
            libres = cursor.fetchone()["c"]
            cursor.execute("SELECT COUNT(*) as c FROM parking_spots WHERE statut='Occupée'")
            occupes = cursor.fetchone()["c"]
            cursor.execute("SELECT COUNT(*) as c FROM parking_spots WHERE statut='Réservée'")
            reservees = cursor.fetchone()["c"]
            cursor.execute("SELECT COUNT(*) as c FROM alertes WHERE resolue=0")
            alertes = cursor.fetchone()["c"]
            cursor.execute("SELECT COUNT(*) as c FROM alertes WHERE resolue=0 AND niveau='Critique'")
            alertes_crit = cursor.fetchone()["c"]
            cursor.execute("SELECT COUNT(*) as c FROM capteurs")
            total_capteurs = cursor.fetchone()["c"]
            cursor.execute("SELECT COUNT(*) as c FROM capteurs WHERE statut != 'online'")
            offline_capteurs = cursor.fetchone()["c"]
            cursor.execute("SELECT COUNT(*) as c FROM paiements")
            total_paiements = cursor.fetchone()["c"]
            cursor.execute("SELECT COUNT(*) as c FROM vehicules")
            total_vehicules = cursor.fetchone()["c"]
            cursor.execute("SELECT COUNT(*) as c FROM stationnements WHERE sortie IS NULL")
            actifs = cursor.fetchone()["c"]
            cursor.execute("SELECT statut, niveauActuel FROM elevator LIMIT 1")
            elev = cursor.fetchone()
        return jsonify({
            "total_places": total,
            "occupied_places": occupes,
            "free_places": libres,
            "reserved_places": reservees,
            "total_alertes": alertes,
            "critical_alertes": alertes_crit,
            "total_capteurs": total_capteurs,
            "offline_capteurs": offline_capteurs,
            "total_paiements": total_paiements,
            "total_vehicules": total_vehicules,
            "active_stationnements": actifs,
            "elevator_status": elev["statut"] if elev else "N/A",
            "elevator_level": elev["niveauActuel"] if elev else 0,
            "occupancy_rate": round(occupes/total*100, 2) if total > 0 else 0.0,
        })
    finally:
        db.close()

# =========================================================
# ADMIN ALERTES
# =========================================================
@app.route("/api/admin/alertes", methods=["GET"])
def admin_alertes():
    current_user = get_current_user_from_token()

    if not current_user:
        return jsonify({
            "success": False,
            "error": "Non authentifié"
        }), 401

    if current_user.get("role") != "admin":
        return jsonify({
            "success": False,
            "error": "Accès réservé aux administrateurs"
        }), 403

    db = get_db()
    try:
        with db.cursor() as cursor:
            cursor.execute("SELECT * FROM alertes WHERE resolue=0 ORDER BY timestamp DESC")
            alertes = cursor.fetchall()
        for a in alertes:
            if a.get("timestamp"):
                a["timestamp"] = a["timestamp"].isoformat()
        return jsonify({"alertes": alertes})
    finally:
        db.close()

@app.route("/api/admin/alertes/vehicules", methods=["GET"])
def admin_vehicle_alertes():
    current_user = get_current_user_from_token()

    if not current_user:
        return jsonify({
            "success": False,
            "error": "Non authentifié"
        }), 401

    if current_user.get("role") != "admin":
        return jsonify({
            "success": False,
            "error": "Accès réservé aux administrateurs"
        }), 403

    db = get_db()
    try:
        with db.cursor() as cursor:
            cursor.execute("SELECT * FROM alertes WHERE resolue=0 AND (type LIKE '%vehicule%' OR type LIKE '%vehicle%' OR type LIKE '%voiture%') ORDER BY timestamp DESC")
            alertes = cursor.fetchall()
        for a in alertes:
            if a.get("timestamp"):
                a["timestamp"] = a["timestamp"].isoformat()
        return jsonify({"alertes": alertes})
    finally:
        db.close()

@app.route("/api/admin/alertes/capteurs", methods=["GET"])
def admin_sensor_alertes():
    current_user = get_current_user_from_token()

    if not current_user:
        return jsonify({
            "success": False,
            "error": "Non authentifié"
        }), 401

    if current_user.get("role") != "admin":
        return jsonify({
            "success": False,
            "error": "Accès réservé aux administrateurs"
        }), 403

    db = get_db()
    try:
        with db.cursor() as cursor:
            cursor.execute("SELECT * FROM alertes WHERE resolue=0 AND (type LIKE '%capteur%' OR type LIKE '%sensor%') ORDER BY timestamp DESC")
            alertes = cursor.fetchall()
        for a in alertes:
            if a.get("timestamp"):
                a["timestamp"] = a["timestamp"].isoformat()
        return jsonify({"alertes": alertes})
    finally:
        db.close()

@app.route("/api/admin/alertes/<int:alerte_id>/resoudre", methods=["PUT"])
def admin_resolve_alerte(alerte_id):
    current_user = get_current_user_from_token()

    if not current_user:
        return jsonify({
            "success": False,
            "error": "Non authentifié"
        }), 401

    if current_user.get("role") != "admin":
        return jsonify({
            "success": False,
            "error": "Accès réservé aux administrateurs"
        }), 403

    db = get_db()
    try:
        with db.cursor() as cursor:
            cursor.execute("UPDATE alertes SET resolue=1 WHERE id=%s", (alerte_id,))
        db.commit()
        return jsonify({"success": True})
    finally:
        db.close()

# =========================================================
# ADMIN USERS
# =========================================================

@app.route("/api/admin/users", methods=["POST"])
def admin_create_user():
    current_user = get_current_user_from_token()

    if not current_user:
        return jsonify({
            "success": False,
            "error": "Non authentifié"
        }), 401

    if current_user.get("role") != "admin":
        return jsonify({
            "success": False,
            "error": "Accès réservé aux administrateurs"
        }), 403

    data = get_request_data()

    nom = data.get("nom", "").strip()
    prenom = data.get("prenom", "").strip()
    email = data.get("email", "").strip().lower()
    password = data.get("password", "")
    role = data.get("role", "utilisateur").strip().lower()
    telephone = data.get("telephone", "").strip()

    if not nom or not prenom or not email or not password:
        return jsonify({
            "success": False,
            "error": "Nom, prénom, email et mot de passe requis"
        }), 400

    if not isinstance(password, str) or len(password) < 8:
        return jsonify({
            "success": False,
            "error": "Le mot de passe doit contenir au moins 8 caractères"
        }), 400

    roles_autorises = ("admin", "utilisateur", "client")

    if role not in roles_autorises:
        return jsonify({
            "success": False,
            "error": "Rôle non autorisé"
        }), 400

    password_hash = generate_password_hash(password)

    db = get_db()

    try:
        with db.cursor() as cursor:
            cursor.execute(
                "SELECT id FROM users WHERE email=%s",
                (email,)
            )

            if cursor.fetchone():
                return jsonify({
                    "success": False,
                    "error": "Email déjà utilisé"
                }), 409

            cursor.execute(
                """
                INSERT INTO users
                (nom, prenom, email, password, telephone, role)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (nom, prenom, email, password_hash, telephone, role)
            )

            new_id = cursor.lastrowid

        db.commit()

        return jsonify({
            "success": True,
            "user": {
                "id": new_id,
                "nom": nom,
                "email": email,
                "role": role
            }
        }), 201

    finally:
        db.close()


# =========================================================
# ADMIN CAPTEURS
# =========================================================
@app.route("/api/admin/capteurs", methods=["GET"])
def admin_capteurs():
    current_user = get_current_user_from_token()

    if not current_user:
        return jsonify({
            "success": False,
            "error": "Non authentifié"
        }), 401

    if current_user.get("role") != "admin":
        return jsonify({
            "success": False,
            "error": "Accès réservé aux administrateurs"
        }), 403

    db = get_db()
    try:
        with db.cursor() as cursor:
            cursor.execute("SELECT * FROM capteurs")
            capteurs = cursor.fetchall()
        return jsonify({"capteurs": capteurs})
    finally:
        db.close()

# =========================================================
# ADMIN VÉHICULES — ENRICHI AVEC PLACE + STATUT DB
# =========================================================
@app.route("/api/admin/vehicules", methods=["GET"])
def admin_vehicules():
    current_user = get_current_user_from_token()

    if not current_user:
        return jsonify({
            "success": False,
            "error": "Non authentifié"
        }), 401

    if current_user.get("role") != "admin":
        return jsonify({
            "success": False,
            "error": "Accès réservé aux administrateurs"
        }), 403

    db = get_db()
    try:
        with db.cursor() as cursor:
            # Jointure avec stationnements actifs pour avoir la place actuelle
            cursor.execute("""
                SELECT 
                    v.id,
                    v.matricule,
                    v.type,
                    COALESCE(v.poids, 0) as poids,
                    COALESCE(v.suspect, 0) as suspect,
                    COALESCE(v.modele, '') as modele,
                    p.numero as place_actuelle,
                    CASE WHEN s.id IS NOT NULL THEN 1 ELSE 0 END as est_gare
                FROM vehicules v
                LEFT JOIN stationnements s 
                    ON v.id = s.vehicle_id AND s.sortie IS NULL
                LEFT JOIN parking_spots p 
                    ON s.parking_spot_id = p.id
                ORDER BY v.id DESC
            """)
            vehicules = cursor.fetchall()
        return jsonify({"vehicules": vehicules})
    finally:
        db.close()

# =========================================================
# ADMIN PARKING
# =========================================================
@app.route("/api/admin/parking", methods=["GET"])
@app.route("/api/admin/parking", methods=["GET"])
def admin_parking():
    current_user = get_current_user_from_token()

    if not current_user:
        return jsonify({
            "success": False,
            "error": "Non authentifié"
        }), 401

    if current_user.get("role") != "admin":
        return jsonify({
            "success": False,
            "error": "Accès réservé aux administrateurs"
        }), 403

    db = get_db()
    try:
        with db.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) as total FROM parking_spots")
            total = cursor.fetchone()["total"]
            cursor.execute("SELECT COUNT(*) as c FROM parking_spots WHERE statut='Libre'")
            libres = cursor.fetchone()["c"]
            cursor.execute("SELECT COUNT(*) as c FROM parking_spots WHERE statut='Occupée'")
            occupes = cursor.fetchone()["c"]
            cursor.execute("SELECT COUNT(*) as c FROM parking_spots WHERE statut='Réservée'")
            reservees = cursor.fetchone()["c"]
        return jsonify({"total": total, "libres": libres, "occupes": occupes, "reservees": reservees})
    finally:
        db.close()

@app.route("/api/admin/parking/niveaux", methods=["GET"])
def admin_parking_levels():
    current_user = get_current_user_from_token()

    if not current_user:
        return jsonify({
            "success": False,
            "error": "Non authentifié"
        }), 401

    if current_user.get("role") != "admin":
        return jsonify({
            "success": False,
            "error": "Accès réservé aux administrateurs"
        }), 403

    db = get_db()
    try:
        with db.cursor() as cursor:
            cursor.execute("SELECT niveau, statut, COUNT(*) as count FROM parking_spots GROUP BY niveau, statut")
            rows = cursor.fetchall()
        niveaux = {}
        for r in rows:
            n = r["niveau"]
            if n not in niveaux:
                niveaux[n] = {"niveau": n, "libelle": "Rez-de-chaussée" if n == 0 else f"Étage {n}", "libres": 0, "occupes": 0, "total": 0}
            niveaux[n]["total"] += r["count"]
            if r["statut"] == "Libre":
                niveaux[n]["libres"] += r["count"]
            elif r["statut"] == "Occupée":
                niveaux[n]["occupes"] += r["count"]
        return jsonify({"niveaux": [niveaux[k] for k in sorted(niveaux.keys())]})
    finally:
        db.close()

@app.route("/api/admin/parking/places", methods=["GET"])
@app.route("/api/admin/parking/places", methods=["GET"])
def admin_parking_places():
    current_user = get_current_user_from_token()

    if not current_user:
        return jsonify({
            "success": False,
            "error": "Non authentifié"
        }), 401

    if current_user.get("role") != "admin":
        return jsonify({
            "success": False,
            "error": "Accès réservé aux administrateurs"
        }), 403

    db = get_db()
    try:
        with db.cursor() as cursor:
            cursor.execute("SELECT * FROM parking_spots ORDER BY niveau, numero")
            places = cursor.fetchall()
        return jsonify({"places": places})
    finally:
        db.close()

# =========================================================
# ADMIN STATIONNEMENTS
# =========================================================
@app.route("/api/admin/stationnements", methods=["GET"])
def admin_stationnements():
    current_user = get_current_user_from_token()

    if not current_user:
        return jsonify({
            "success": False,
            "error": "Non authentifié"
        }), 401

    if current_user.get("role") != "admin":
        return jsonify({
            "success": False,
            "error": "Accès réservé aux administrateurs"
        }), 403

    db = get_db()
    try:
        with db.cursor() as cursor:
            cursor.execute("SELECT * FROM stationnements ORDER BY entree DESC")
            rows = cursor.fetchall()
        for r in rows:
            if r.get("entree"):
                r["entree"] = r["entree"].isoformat()
            if r.get("sortie"):
                r["sortie"] = r["sortie"].isoformat()
        return jsonify({"stationnements": rows})
    finally:
        db.close()

# =========================================================
# ADMIN PAIEMENTS
# =========================================================
@app.route("/api/admin/paiements", methods=["GET"])
def admin_paiements():
    current_user = get_current_user_from_token()

    if not current_user:
        return jsonify({
            "success": False,
            "error": "Non authentifié"
        }), 401

    if current_user.get("role") != "admin":
        return jsonify({
            "success": False,
            "error": "Accès réservé aux administrateurs"
        }), 403

    db = get_db()
    try:
        with db.cursor() as cursor:
            cursor.execute("SELECT * FROM paiements WHERE type='parking'")
            paiements = cursor.fetchall()
        return jsonify({"paiements": paiements})
    finally:
        db.close()

@app.route("/api/admin/paiements/parking", methods=["GET"])
def admin_parking_payments():
    current_user = get_current_user_from_token()

    if not current_user:
        return jsonify({
            "success": False,
            "error": "Non authentifié"
        }), 401

    if current_user.get("role") != "admin":
        return jsonify({
            "success": False,
            "error": "Accès réservé aux administrateurs"
        }), 403

    db = get_db()
    try:
        with db.cursor() as cursor:
            cursor.execute("SELECT * FROM paiements WHERE type='parking'")
            paiements = cursor.fetchall()
        return jsonify({"paiements": paiements})
    finally:
        db.close()

@app.route(
    "/api/admin/paiements/<int:payment_id>/confirmer",
    methods=["PUT"]
)
def admin_confirm_parking_payment(payment_id):
    current_user = get_current_user_from_token()

    if not current_user:
        return jsonify({
            "success": False,
            "error": "Non authentifié"
        }), 401

    if current_user.get("role") != "admin":
        return jsonify({
            "success": False,
            "error": "Accès réservé aux administrateurs"
        }), 403

    db = get_db()

    try:
        with db.cursor() as cursor:
            cursor.execute("""
                SELECT id, statut, type, payment_method
                FROM paiements
                WHERE id = %s
                FOR UPDATE
            """, (payment_id,))

            payment = cursor.fetchone()

            if not payment:
                db.rollback()
                return jsonify({
                    "success": False,
                    "error": "Paiement introuvable"
                }), 404

            if str(payment.get("type", "")).lower() != "parking":
                db.rollback()
                return jsonify({
                    "success": False,
                    "error": "Ce paiement n'est pas un paiement parking"
                }), 400

            if str(payment.get("payment_method", "")).lower() != "cash":
                db.rollback()
                return jsonify({
                    "success": False,
                    "error": "Seuls les paiements en espèces peuvent être confirmés"
                }), 400

            current_status = str(payment.get("statut", "")).lower()

            if current_status == "paid":
                db.commit()
                return jsonify({
                    "success": True,
                    "already_confirmed": True,
                    "payment_id": payment_id,
                    "status": "paid",
                    "message": "Ce paiement est déjà confirmé"
                }), 200

            if current_status != "pending":
                db.rollback()
                return jsonify({
                    "success": False,
                    "error": "Ce paiement ne peut pas être confirmé"
                }), 409

            cursor.execute("""
                UPDATE paiements
                SET statut = 'paid'
                WHERE id = %s AND statut = 'pending'
            """, (payment_id,))

        db.commit()

        return jsonify({
            "success": True,
            "already_confirmed": False,
            "payment_id": payment_id,
            "status": "paid",
            "message": "Paiement en espèces confirmé avec succès"
        }), 200

    except Exception:
        db.rollback()
        app.logger.exception(
            "Erreur lors de la confirmation du paiement %s",
            payment_id
        )
        return jsonify({
            "success": False,
            "error": "Erreur interne lors de la confirmation du paiement"
        }), 500

    finally:
        db.close()

@app.route("/api/admin/paiements/ev", methods=["GET"])
def admin_ev_payments():
    current_user = get_current_user_from_token()

    if not current_user:
        return jsonify({
            "success": False,
            "error": "Non authentifié"
        }), 401

    if current_user.get("role") != "admin":
        return jsonify({
            "success": False,
            "error": "Accès réservé aux administrateurs"
        }), 403

    db = get_db()
    try:
        with db.cursor() as cursor:
            cursor.execute("SELECT * FROM ev_charging_payments")
            paiements = cursor.fetchall()
        for p in paiements:
            if p.get("started_at"):
                p["started_at"] = p["started_at"].isoformat()
            if p.get("finished_at"):
                p["finished_at"] = p["finished_at"].isoformat()
        return jsonify({"paiements": paiements})
    finally:
        db.close()

# =========================================================
# ADMIN ASCENSEUR
# =========================================================
@app.route("/api/admin/ascenseur", methods=["GET"])
def admin_ascenseur():
    current_user = get_current_user_from_token()

    if not current_user:
        return jsonify({
            "success": False,
            "error": "Non authentifié"
        }), 401

    if current_user.get("role") != "admin":
        return jsonify({
            "success": False,
            "error": "Accès réservé aux administrateurs"
        }), 403

    db = get_db()
    try:
        with db.cursor() as cursor:
            cursor.execute("SELECT * FROM elevator LIMIT 1")
            elev = cursor.fetchone()
        return jsonify({"ascenseur": elev})
    finally:
        db.close()

# =========================================================
# ADMIN NOTIFICATIONS
# =========================================================
@app.route("/api/admin/notifications", methods=["GET"])
def admin_notifications():
    current_user = get_current_user_from_token()

    if not current_user:
        return jsonify({
            "success": False,
            "error": "Non authentifié"
        }), 401

    if current_user.get("role") != "admin":
        return jsonify({
            "success": False,
            "error": "Accès réservé aux administrateurs"
        }), 403

    db = get_db()
    try:
        with db.cursor() as cursor:
            cursor.execute("SELECT * FROM notifications ORDER BY created_at DESC")
            notifs = cursor.fetchall()
        for n in notifs:
            if n.get("created_at"):
                n["created_at"] = n["created_at"].isoformat()
        return jsonify({"notifications": notifs})
    finally:
        db.close()

@app.route("/api/admin/notifications/<int:notification_id>/read", methods=["PUT"])
def mark_notification_read(notification_id):
    current_user = get_current_user_from_token()

    if not current_user:
        return jsonify({
            "success": False,
            "error": "Non authentifié"
        }), 401

    if current_user.get("role") != "admin":
        return jsonify({
            "success": False,
            "error": "Accès réservé aux administrateurs"
        }), 403

    db = get_db()
    try:
        with db.cursor() as cursor:
            cursor.execute("UPDATE notifications SET is_read=1 WHERE id=%s", (notification_id,))
        db.commit()
        return jsonify({"success": True})
    finally:
        db.close()

@app.route("/api/admin/notifications/read-all", methods=["PUT"])
def mark_all_notifications_read():
    current_user = get_current_user_from_token()

    if not current_user:
        return jsonify({
            "success": False,
            "error": "Non authentifié"
        }), 401

    if current_user.get("role") != "admin":
        return jsonify({
            "success": False,
            "error": "Accès réservé aux administrateurs"
        }), 403

    db = get_db()
    try:
        with db.cursor() as cursor:
            cursor.execute("UPDATE notifications SET is_read=1")
        db.commit()
        return jsonify({"success": True})
    finally:
        db.close()

# =========================================================
# ADMIN BLACKLIST
# =========================================================
@app.route("/api/admin/blacklist", methods=["GET"])
def admin_blacklist():
    current_user = get_current_user_from_token()

    if not current_user:
        return jsonify({
            "success": False,
            "error": "Non authentifié"
        }), 401

    if current_user.get("role") != "admin":
        return jsonify({
            "success": False,
            "error": "Accès réservé aux administrateurs"
        }), 403

    db = get_db()
    try:
        with db.cursor() as cursor:
            cursor.execute("SELECT * FROM blacklist_events ORDER BY detected_at DESC")
            events = cursor.fetchall()
        for e in events:
            if e.get("detected_at"):
                e["detected_at"] = e["detected_at"].isoformat()
        return jsonify({"events": events})
    finally:
        db.close()

# =========================================================
# ADMIN STATS
# =========================================================
@app.route("/api/admin/stats/overview", methods=["GET"])
def admin_stats_overview():
    current_user = get_current_user_from_token()

    if not current_user:
        return jsonify({
            "success": False,
            "error": "Non authentifié"
        }), 401

    if current_user.get("role") != "admin":
        return jsonify({
            "success": False,
            "error": "Accès réservé aux administrateurs"
        }), 403

    db = get_db()
    try:
        with db.cursor() as cursor:
            cursor.execute("SELECT SUM(montant) as total FROM paiements WHERE statut='paid'")
            rev = cursor.fetchone()["total"] or 0
            cursor.execute("SELECT COUNT(*) as c FROM ev_charging_payments")
            ev_count = cursor.fetchone()["c"]
            cursor.execute("SELECT COUNT(*) as c FROM vehicules")
            avg_traffic = cursor.fetchone()["c"]
        return jsonify({
            "weekly_revenue": float(rev),
            "average_daily_traffic": avg_traffic,
            "average_parking_duration_hours": 2.5,
            "weekly_ev_charges": ev_count,
            "weekly_traffic": [
                {"label": "Lun", "value": 18}, {"label": "Mar", "value": 22},
                {"label": "Mer", "value": 20}, {"label": "Jeu", "value": 25},
                {"label": "Ven", "value": 29}, {"label": "Sam", "value": 16},
                {"label": "Dim", "value": 11},
            ],
            "revenue_series": [
                {"label": "Lun", "value": 120.0}, {"label": "Mar", "value": 145.5},
                {"label": "Mer", "value": 132.0}, {"label": "Jeu", "value": 180.0},
                {"label": "Ven", "value": 210.0}, {"label": "Sam", "value": 95.0},
                {"label": "Dim", "value": 76.0},
            ],
            "weight_series": [
                {"label": "SUV", "average_weight": 1800.0},
                {"label": "Citadine", "average_weight": 1100.0},
                {"label": "Berline", "average_weight": 1450.0},
                {"label": "Utilitaire", "average_weight": 2200.0},
            ],
        })
    finally:
        db.close()

# =========================================================
# CLIENT / VÉHICULE / RÉSERVATION
# =========================================================
@app.route("/api/vehicules", methods=["GET"])
def get_vehicules():
    current_user = get_current_user_from_token()

    if not current_user:
        return jsonify({
            "success": False,
            "error": "Non authentifie"
        }), 401

    if current_user.get("role") != "admin":
        return jsonify({
            "success": False,
            "error": "Acces reserve aux administrateurs"
        }), 403

    db = get_db()
    try:
        with db.cursor() as cursor:
            cursor.execute("SELECT * FROM vehicules")
            vehicules = cursor.fetchall()
        return jsonify({"vehicules": vehicules})
    finally:
        db.close()


@app.route("/api/reservation", methods=["POST"])

def create_reservation():
    current_user = get_current_user_from_token()

    if not current_user:
        return jsonify({"success": False, "error": "Non authentifié"}), 401

    data = get_request_data()

    distance = data.get("distance", 0)
    temps_trajet = data.get("temps_trajet", 0)
    charge = data.get("charge_supplementaire", 0)
    plaque = str(data.get("plaque", "INCONNUE")).strip().upper()
    modele = data.get("modele", "Véhicule")

    try:
        date_debut = datetime.fromisoformat(
            str(data.get("date_debut", datetime.now().isoformat())).replace("Z", "+00:00")
        )
        date_fin = datetime.fromisoformat(
            str(data.get("date_fin", (datetime.now() + timedelta(hours=2)).isoformat())).replace("Z", "+00:00")
        )

        if date_debut.tzinfo is not None:
            date_debut = date_debut.astimezone().replace(tzinfo=None)
        if date_fin.tzinfo is not None:
            date_fin = date_fin.astimezone().replace(tzinfo=None)

        if date_fin <= date_debut:
            return jsonify({
                "success": False,
                "error": "La date de fin doit étre postérieure à la date de début"
            }), 400

        if date_fin <= datetime.now():
            return jsonify({
                "success": False,
                "error": "La date de fin doit étre dans le futur"
            }), 400

    except (TypeError, ValueError):
        return jsonify({
            "success": False,
            "error": "Format de date invalide"
        }), 400

    db = get_db()
    try:
        with db.cursor() as cursor:
            expirer_reservations(cursor)

            # Vérifier que le véhicule appartient au client connecté.
            cursor.execute("""
                SELECT id, user_id
                FROM vehicules
                WHERE user_id = %s
                  AND (
                      UPPER(matricule) = %s
                      OR UPPER(plaque) = %s
                  )
                LIMIT 1
                FOR UPDATE
            """, (
                current_user["id"],
                plaque,
                plaque
            ))

            owned_vehicle = cursor.fetchone()

            if not owned_vehicle:
                db.rollback()

                return jsonify({
                    "success": False,
                    "error": "Ce véhicule n'est pas enregistré dans votre compte. Ajoutez-le dans Mes véhicules avant de réserver."
                }), 403

            cursor.execute("""
                SELECT id, numero, niveau
                FROM parking_spots
                WHERE statut = 'Libre'
                ORDER BY niveau, numero
                LIMIT 1
                FOR UPDATE
            """)
            free_spot = cursor.fetchone()

            if not free_spot:
                db.commit()
                return jsonify({
                    "success": False,
                    "error": "Aucune place libre"
                }), 409

            import random
            import string
            code = "RES" + "".join(random.choices(string.digits, k=6))

            cursor.execute("""
                UPDATE parking_spots
                SET statut = 'Réservée'
                WHERE id = %s AND statut = 'Libre'
            """, (free_spot["id"],))

            if cursor.rowcount != 1:
                db.rollback()
                return jsonify({
                    "success": False,
                    "error": "Cette place vient d'étre attribuée. Réessayez."
                }), 409

            cursor.execute("""
                INSERT INTO reservations
                (user_id, code_confirmation, date_debut, date_fin,
                 plaque, modele, charge, montant, statut, emplacement)
                VALUES (%s, %s, %s, %s, %s, %s, %s, 20.0, 'confirmée', %s)
            """, (
                current_user["id"],
                code,
                date_debut.strftime("%Y-%m-%d %H:%M:%S"),
                date_fin.strftime("%Y-%m-%d %H:%M:%S"),
                plaque,
                modele,
                charge,
                free_spot["numero"]
            ))

            new_id = cursor.lastrowid

        db.commit()

        return jsonify({
            "success": True,
            "reservation_id": new_id,
            "code_confirmation": code,
            "distance": distance,
            "temps_trajet": temps_trajet,
            "charge": charge,
            "place": {
                "id": free_spot["id"],
                "numero": free_spot["numero"],
                "statut": "Réservée"
            },
            "heure_arrivee_estimee": (
                datetime.now() + timedelta(minutes=int(temps_trajet))
            ).strftime("%H:%M")
        })

    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

@app.route("/api/reservations/historique", methods=["GET"])

def reservation_history():
    current_user = get_current_user_from_token()

    if not current_user:
        return jsonify({"success": False, "error": "Non authentifié"}), 401

    db = get_db()
    try:
        with db.cursor() as cursor:
            expirer_reservations(cursor)
            db.commit()

            if current_user.get("role") == "admin":
                cursor.execute("""
                    SELECT *
                    FROM reservations
                    ORDER BY date_reservation DESC
                """)
            else:
                cursor.execute("""
                    SELECT *
                    FROM reservations
                    WHERE user_id = %s
                    ORDER BY date_reservation DESC
                """, (current_user["id"],))

            reservations = cursor.fetchall()

        for reservation in reservations:
            for field in ["date_reservation", "date_debut", "date_fin"]:
                value = reservation.get(field)
                if value and hasattr(value, "isoformat"):
                    reservation[field] = value.isoformat()

        return jsonify({
            "success": True,
            "reservations": reservations
        })
    finally:
        db.close()

@app.route("/api/reservation/<int:reservation_id>/annuler", methods=["POST"])

def cancel_reservation(reservation_id):
    current_user = get_current_user_from_token()

    if not current_user:
        return jsonify({"success": False, "error": "Non authentifié"}), 401

    db = get_db()
    try:
        with db.cursor() as cursor:
            cursor.execute("""
                SELECT id, user_id, emplacement, statut
                FROM reservations
                WHERE id = %s
                FOR UPDATE
            """, (reservation_id,))
            reservation = cursor.fetchone()

            if not reservation:
                return jsonify({
                    "success": False,
                    "error": "Réservation introuvable"
                }), 404

            if (
                current_user.get("role") != "admin"
                and reservation["user_id"] != current_user["id"]
            ):
                return jsonify({
                    "success": False,
                    "error": "Réservation introuvable"
                }), 404

            if reservation["statut"] == "annulée":
                return jsonify({
                    "success": False,
                    "error": "Réservation déjà annulée"
                }), 409

            if reservation["statut"] == "expirée":
                return jsonify({
                    "success": False,
                    "error": "Cette réservation a déjà expiré"
                }), 409

            cursor.execute("""
                SELECT COUNT(*) AS total
                FROM stationnements
                WHERE reservation_id = %s
                  AND sortie IS NULL
            """, (reservation_id,))
            active_session = cursor.fetchone()["total"]

            if active_session:
                return jsonify({
                    "success": False,
                    "error": "Impossible d'annuler : un véhicule utilise déjà cette réservation"
                }), 409

            cursor.execute("""
                UPDATE reservations
                SET statut = 'annulée'
                WHERE id = %s
            """, (reservation_id,))

            numero = reservation.get("emplacement")
            if numero:
                cursor.execute("""
                    SELECT id, statut
                    FROM parking_spots
                    WHERE numero = %s
                    FOR UPDATE
                """, (numero,))
                spot = cursor.fetchone()

                if spot and spot["statut"] == "Réservée":
                    cursor.execute("""
                        SELECT COUNT(*) AS total
                        FROM stationnements
                        WHERE parking_spot_id = %s
                          AND sortie IS NULL
                    """, (spot["id"],))
                    active = cursor.fetchone()["total"]

                    cursor.execute("""
                        SELECT COUNT(*) AS total
                        FROM reservations
                        WHERE emplacement = %s
                          AND id <> %s
                          AND statut = 'confirmée'
                          AND date_fin >= NOW()
                    """, (numero, reservation_id))
                    protected = cursor.fetchone()["total"]

                    if active == 0 and protected == 0:
                        cursor.execute("""
                            UPDATE parking_spots
                            SET statut = 'Libre'
                            WHERE id = %s AND statut = 'Réservée'
                        """, (spot["id"],))

        db.commit()

        return jsonify({
            "success": True,
            "message": "Réservation annulée",
            "reservation_id": reservation_id
        }), 200

    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

@app.route("/api/payment/process", methods=["POST"])
def process_payment():
    current_user = get_current_user_from_token()

    if not current_user:
        return jsonify({
            "success": False,
            "error": "Non authentifié"
        }), 401

    data = get_request_data()

    reservation_id = data.get("reservation_id")
    reservation_code = data.get("reservation_code")
    payment_method = data.get("payment_method", "").strip().lower()

    if payment_method != "cash":
        return jsonify({
            "success": False,
            "error": "Ce mode de paiement n'est pas encore disponible"
        }), 501

    if not reservation_id or not reservation_code:
        return jsonify({
            "success": False,
            "error": "Identifiant et code de réservation requis"
        }), 400

    db = get_db()

    try:
        with db.cursor() as cursor:

            cursor.execute("""
                SELECT id, user_id, code_confirmation, montant, statut
                FROM reservations
                WHERE id=%s AND code_confirmation=%s
                FOR UPDATE
            """, (reservation_id, reservation_code))

            reservation = cursor.fetchone()

            if not reservation:
                return jsonify({
                    "success": False,
                    "error": "Réservation introuvable"
                }), 404

            if int(reservation["user_id"]) != int(current_user["id"]):
                return jsonify({
                    "success": False,
                    "error": "Cette réservation ne vous appartient pas"
                }), 403

            statut_reservation = str(
                reservation.get("statut") or ""
            ).strip().lower()

            if statut_reservation in ("annulée", "annulee"):
                return jsonify({
                    "success": False,
                    "error": "Cette réservation a été annulée"
                }), 409

            montant = float(reservation["montant"] or 0)

            if montant <= 0:
                return jsonify({
                    "success": False,
                    "error": "Montant de réservation invalide"
                }), 400

            cursor.execute("""
                SELECT id, statut, montant
                FROM paiements
                WHERE reservation_id=%s AND user_id=%s
                ORDER BY id DESC
                LIMIT 1
            """, (reservation_id, current_user["id"]))

            paiement_existant = cursor.fetchone()

            if paiement_existant:
                statut_paiement = str(
                    paiement_existant["statut"] or ""
                ).lower()

                if statut_paiement == "paid":
                    return jsonify({
                        "success": False,
                        "error": "Cette réservation est déjà payée"
                    }), 409

                if statut_paiement == "pending":
                    db.commit()

                    return jsonify({
                        "success": True,
                        "status": "pending",
                        "transaction_id": (
                            f"PAY-{paiement_existant['id']}"
                        ),
                        "montant": float(
                            paiement_existant["montant"]
                        ),
                        "message": "Paiement en espèces en attente"
                    }), 200

            cursor.execute("""
                INSERT INTO paiements
                (montant, statut, type, reservation_id,
                 user_id, payment_method)
                VALUES (%s, 'pending', 'parking', %s, %s, 'cash')
            """, (
                montant,
                reservation_id,
                current_user["id"]
            ))

            new_id = cursor.lastrowid

        db.commit()

        return jsonify({
            "success": True,
            "status": "pending",
            "transaction_id": f"PAY-{new_id}",
            "montant": montant,
            "message": "Paiement en espèces à régler à la sortie"
        }), 201

    finally:
        db.close()



# =========================================================
# GESTION DES VEHICULES DU CLIENT
# =========================================================

@app.route("/api/mes-vehicules", methods=["GET", "POST"])
def mes_vehicules():
    current_user = get_current_user_from_token()

    if not current_user:
        return jsonify({
            "success": False,
            "error": "Non authentifié"
        }), 401

    db = get_db()

    try:
        with db.cursor() as cursor:

            if request.method == "GET":

                cursor.execute("""
                    SELECT
                        v.id,
                        v.matricule,
                        v.plaque,
                        v.modele,
                        v.type,
                        v.suspect,
                        EXISTS (
                            SELECT 1
                            FROM stationnements s
                            WHERE s.vehicle_id = v.id
                              AND s.sortie IS NULL
                        ) AS est_gare
                    FROM vehicules v
                    WHERE v.user_id = %s
                    ORDER BY v.id DESC
                """, (current_user["id"],))

                vehicles = cursor.fetchall()

                return jsonify({
                    "success": True,
                    "vehicules": vehicles
                }), 200

            data = get_request_data() or {}

            plaque = str(
                data.get("plaque", data.get("matricule", ""))
            ).strip().upper()

            modele = str(data.get("modele", "Véhicule")).strip()
            type_vehicule = str(data.get("type", "Voiture")).strip()

            if not plaque or len(plaque) > 20:
                return jsonify({
                    "success": False,
                    "error": "Plaque manquante ou invalide."
                }), 400

            if not modele:
                modele = "Véhicule"

            if len(modele) > 100 or len(type_vehicule) > 50:
                return jsonify({
                    "success": False,
                    "error": "Informations du véhicule trop longues."
                }), 400

            cursor.execute("""
                SELECT id, user_id
                FROM vehicules
                WHERE UPPER(matricule) = %s
                   OR UPPER(plaque) = %s
                LIMIT 1
                FOR UPDATE
            """, (plaque, plaque))

            existing = cursor.fetchone()

            if existing:

                if existing["user_id"] != current_user["id"]:
                    db.rollback()

                    return jsonify({
                        "success": False,
                        "error": "Cette plaque est déjà associée à un autre compte ou n'a pas de propriétaire vérifié."
                    }), 409

                cursor.execute("""
                    UPDATE vehicules
                    SET modele = %s,
                        type = %s
                    WHERE id = %s
                      AND user_id = %s
                """, (
                    modele,
                    type_vehicule,
                    existing["id"],
                    current_user["id"]
                ))

                vehicle_id = existing["id"]

            else:

                cursor.execute("""
                    INSERT INTO vehicules (
                        user_id,
                        matricule,
                        plaque,
                        modele,
                        type
                    )
                    VALUES (%s, %s, %s, %s, %s)
                """, (
                    current_user["id"],
                    plaque,
                    plaque,
                    modele,
                    type_vehicule
                ))

                vehicle_id = cursor.lastrowid

        db.commit()

        return jsonify({
            "success": True,
            "message": "Véhicule enregistré avec succès.",
            "vehicle_id": vehicle_id,
            "plaque": plaque
        }), 201

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()

@app.route("/api/stationnement/actif", methods=["GET"])
def get_stationnement_actif():
    current_user = get_current_user_from_token()

    if not current_user:
        return jsonify({
            "success": False,
            "error": "Non authentifié"
        }), 401

    db = get_db()
    try:
        with db.cursor() as cursor:
            cursor.execute("""
                SELECT s.*, v.matricule, p.numero 
                FROM stationnements s 
                LEFT JOIN vehicules v ON s.vehicle_id=v.id 
                LEFT JOIN parking_spots p ON s.parking_spot_id=p.id 
                WHERE s.sortie IS NULL
                  AND v.user_id = %s
                LIMIT 1
            """, (current_user["id"],))
            stat = cursor.fetchone()
        if not stat:
            return jsonify({"has_active": False, "stationnement": None})
        if stat.get("entree"):
            stat["entree"] = stat["entree"].isoformat()
        numero = stat.get("numero", "P0-00")
        niveau = int(numero[1]) if numero and len(numero) > 1 else 0
        return jsonify({
            "has_active": True,
            "stationnement": {
                "id": stat["id"],
                "vehicle_id": stat["vehicle_id"],
                "parking_spot_id": stat["parking_spot_id"],
                "entree": stat["entree"],
                "sortie": None,
                "plaque": stat.get("matricule"),
                "place_numero": numero,
                "niveau": niveau,
                "box": numero,
                "emplacement": f"Place {numero}",
                "date_entree": stat["entree"],
                "qr_code": f"PARKING:{stat.get('matricule')}:{stat['id']}",
                "rfid_ticket": f"RFID:{stat['id']}",
            }
        })
    finally:
        db.close()

@app.route("/api/vehicule/<string:plaque>/localisation", methods=["GET"])
def localiser_vehicule(plaque):
    current_user = get_current_user_from_token()

    if not current_user:
        return jsonify({
            "success": False,
            "error": "Non authentifié"
        }), 401

    db = get_db()
    try:
        with db.cursor() as cursor:
            cursor.execute("""
                SELECT v.*, s.id as stat_id, s.parking_spot_id, p.numero 
                FROM vehicules v 
                LEFT JOIN stationnements s ON v.id=s.vehicle_id AND s.sortie IS NULL 
                LEFT JOIN parking_spots p ON s.parking_spot_id=p.id 
                WHERE v.matricule=%s
                  AND v.user_id=%s
            """, (plaque, current_user["id"]))
            result = cursor.fetchone()
        if not result:
            return jsonify({"trouve": False, "message": f"Véhicule {plaque} introuvable"}), 404
        if not result.get("stat_id"):
            return jsonify({"trouve": False, "message": f"Aucun stationnement actif pour {plaque}"}), 404
        numero = result.get("numero")
        niveau = int(numero[1]) if numero and len(numero) > 1 else 0
        return jsonify({
            "trouve": True,
            "vehicle_id": result["id"],
            "matricule": result["matricule"],
            "niveau": niveau,
            "place_id": result["parking_spot_id"],
            "place": numero,
            "message": f"Votre véhicule {plaque} est à la place {numero}",
        })
    finally:
        db.close()

# =========================================================
# ALPR — VÉRIFICATION PLAQUE
# =========================================================

# =========================================================
# SECURISATION DES ENTREES VEHICULES
# =========================================================

_ENTRY_AUTH_TABLE_READY = False
_ENTRY_AUTH_TTL_SECONDS = 90


def _verifier_authentification_equipement():
    """Authentification independante du futur Raspberry Pi."""

    configured_key = os.environ.get(
        "PARKING_DEVICE_API_KEY", ""
    ).strip()

    provided_key = request.headers.get(
        "X-Device-Key", ""
    ).strip()

    if not configured_key:
        return jsonify({
            "success": False,
            "error": "Authentification equipement non configuree."
        }), 503

    if not provided_key or not hmac.compare_digest(
        configured_key,
        provided_key
    ):
        return jsonify({
            "success": False,
            "error": "Equipement non autorise."
        }), 401

    return None


def _ensure_entry_authorizations_table():
    """Cree la table technique des autorisations temporaires."""

    global _ENTRY_AUTH_TABLE_READY

    if _ENTRY_AUTH_TABLE_READY:
        return

    db = get_db()

    try:
        with db.cursor() as cursor:
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS entree_autorisations (
                    id BIGINT NOT NULL AUTO_INCREMENT,
                    token_hash CHAR(64) NOT NULL,
                    matricule VARCHAR(20) NOT NULL,
                    parking_spot_id INT NOT NULL,
                    reservation_id INT DEFAULT NULL,
                    etage INT NOT NULL DEFAULT 0,
                    poids FLOAT NOT NULL DEFAULT 0,
                    statut VARCHAR(20) NOT NULL DEFAULT 'pending',
                    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    expires_at DATETIME NOT NULL,
                    consumed_at DATETIME DEFAULT NULL,
                    PRIMARY KEY (id),
                    UNIQUE KEY uq_entree_auth_token (token_hash),
                    KEY idx_entree_auth_plate (
                        matricule, statut, expires_at
                    ),
                    KEY idx_entree_auth_spot (
                        parking_spot_id, statut, expires_at
                    ),
                    KEY idx_entree_auth_reservation (reservation_id)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
            """)

        db.commit()
        _ENTRY_AUTH_TABLE_READY = True

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()


def _normaliser_donnees_entree(data):
    """Valide les donnees recues."""

    if not isinstance(data, dict):
        raise ValueError("Donnees invalides.")

    matricule = str(
        data.get("plaque", data.get("matricule", ""))
    ).strip().upper()

    if not matricule or len(matricule) > 20:
        raise ValueError("Plaque manquante ou invalide.")

    try:
        poids = float(data.get("poids", 0))
        etage = int(data.get("etage", 0))
    except (TypeError, ValueError):
        raise ValueError("Poids ou etage invalide.")

    if not math.isfinite(poids) or poids < 0 or poids > 100000:
        raise ValueError("Poids invalide.")

    if etage < 0:
        raise ValueError("Etage invalide.")

    return matricule, poids, etage


def _acquerir_verrou_plaque(cursor, matricule):
    """
    Verrou MySQL par plaque.
    Evite deux preautorisations ou entrees simultanees
    pour le meme vehicule.
    """

    lock_suffix = hashlib.sha256(
        matricule.encode("utf-8")
    ).hexdigest()[:56]

    lock_name = "entry:" + lock_suffix

    cursor.execute(
        "SELECT GET_LOCK(%s, 5) AS acquired",
        (lock_name,)
    )

    result = cursor.fetchone()

    if not result or result.get("acquired") != 1:
        return None

    return lock_name


def _liberer_verrou_plaque(db, lock_name):
    """Libere le verrou MySQL de la plaque."""

    if not lock_name:
        return

    try:
        with db.cursor() as cursor:
            cursor.execute(
                "SELECT RELEASE_LOCK(%s)",
                (lock_name,)
            )
            cursor.fetchone()
    except Exception:
        app.logger.exception(
            "Impossible de liberer le verrou de plaque."
        )


# =========================================================
# 1. PREAUTORISATION : RECEPTION DE LA PLAQUE
# =========================================================

@app.route("/api/plaque", methods=["POST"])
def recevoir_plaque():

    auth_error = _verifier_authentification_equipement()

    if auth_error:
        return auth_error

    try:
        data = request.get_json(silent=True) or {}

        matricule, poids, etage_demande = (
            _normaliser_donnees_entree(data)
        )

    except ValueError as error:
        return jsonify({
            "success": False,
            "action": "REFUS",
            "error": str(error)
        }), 400

    _ensure_entry_authorizations_table()

    db = get_db()
    lock_name = None

    try:
        with db.cursor() as cursor:

            lock_name = _acquerir_verrou_plaque(
                cursor,
                matricule
            )

            if not lock_name:
                db.rollback()

                return jsonify({
                    "success": False,
                    "action": "REFUS",
                    "error": "Une autre operation est en cours pour cette plaque."
                }), 409

            # -------------------------------------------------
            # VEHICULE ET SUSPECT
            # -------------------------------------------------

            cursor.execute("""
                SELECT id, suspect, user_id
                FROM vehicules
                WHERE matricule = %s OR plaque = %s
                LIMIT 1
                FOR UPDATE
            """, (matricule, matricule))

            vehicule = cursor.fetchone()

            # Un véhicule doit appartenir à un compte client.
            if not vehicule or vehicule.get("user_id") is None:
                db.rollback()

                return jsonify({
                    "success": False,
                    "action": "REFUS",
                    "plaque": matricule,
                    "raison": "Véhicule non enregistré auprès d'un compte client."
                }), 403

            if vehicule and vehicule.get("suspect"):

                cursor.execute("""
                    INSERT INTO alertes (
                        type,
                        message,
                        niveau,
                        source,
                        vehicule_matricule
                    )
                    VALUES (
                        'Intrusion vehicule',
                        %s,
                        'Critique',
                        'ALPR',
                        %s
                    )
                """, (
                    "Vehicule suspect : " + matricule,
                    matricule
                ))

                db.commit()

                return jsonify({
                    "success": True,
                    "action": "REFUS",
                    "plaque": matricule,
                    "raison": "Vehicule suspect"
                }), 200

            # -------------------------------------------------
            # LISTE NOIRE
            # -------------------------------------------------

            cursor.execute("""
                SELECT raison
                FROM liste_noire
                WHERE plaque = %s
                LIMIT 1
                FOR UPDATE
            """, (matricule,))

            blacklisted = cursor.fetchone()

            if blacklisted:

                cursor.execute("""
                    INSERT INTO alertes (
                        type,
                        message,
                        niveau,
                        source,
                        vehicule_matricule
                    )
                    VALUES (
                        'Intrusion vehicule',
                        %s,
                        'Critique',
                        'ALPR',
                        %s
                    )
                """, (
                    "Vehicule en liste noire : "
                    + matricule
                    + " - "
                    + str(blacklisted["raison"]),
                    matricule
                ))

                db.commit()

                return jsonify({
                    "success": True,
                    "action": "REFUS",
                    "plaque": matricule,
                    "raison": blacklisted["raison"]
                }), 200

            # -------------------------------------------------
            # STATIONNEMENT DEJA ACTIF
            # -------------------------------------------------

            cursor.execute("""
                SELECT id
                FROM stationnements
                WHERE matricule = %s
                  AND sortie IS NULL
                LIMIT 1
                FOR UPDATE
            """, (matricule,))

            if cursor.fetchone():

                db.rollback()

                return jsonify({
                    "success": False,
                    "action": "REFUS",
                    "plaque": matricule,
                    "raison": "Vehicule deja stationne"
                }), 409

            # -------------------------------------------------
            # AUTORISATION DEJA EN COURS
            # -------------------------------------------------

            cursor.execute("""
                SELECT id
                FROM entree_autorisations
                WHERE matricule = %s
                  AND statut = 'pending'
                  AND expires_at > NOW()
                LIMIT 1
                FOR UPDATE
            """, (matricule,))

            if cursor.fetchone():

                db.rollback()

                return jsonify({
                    "success": False,
                    "action": "REFUS",
                    "plaque": matricule,
                    "raison": "Une autorisation d'entree est deja en cours."
                }), 409

            # Marquer les anciennes autorisations expirees.
            cursor.execute("""
                UPDATE entree_autorisations
                SET statut = 'expired'
                WHERE matricule = %s
                  AND statut = 'pending'
                  AND expires_at <= NOW()
            """, (matricule,))

            # -------------------------------------------------
            # RECHERCHE D'UNE RESERVATION
            # -------------------------------------------------

            cursor.execute("""
                SELECT
                    id,
                    emplacement,
                    date_debut,
                    date_fin,
                    statut,
                    user_id
                FROM reservations
                WHERE UPPER(plaque) = %s
                  AND statut = %s
                  AND date_fin >= NOW()
                ORDER BY date_debut ASC
                LIMIT 1
                FOR UPDATE
            """, (matricule, "confirm\u00e9e"))

            reservation = cursor.fetchone()

            if (
                reservation
                and reservation.get("user_id") != vehicule["user_id"]
            ):
                db.rollback()

                return jsonify({
                    "success": False,
                    "action": "REFUS",
                    "plaque": matricule,
                    "raison": "Le véhicule et la réservation ne correspondent pas au même propriétaire."
                }), 403

            reservation_id = None

            if reservation:

                if (
                    reservation["date_debut"] is not None
                    and reservation["date_debut"] > datetime.now()
                ):

                    db.rollback()

                    return jsonify({
                        "success": False,
                        "action": "REFUS",
                        "plaque": matricule,
                        "raison": "La reservation n'a pas encore commence."
                    }), 409

                numero = reservation.get("emplacement")

                if not numero:

                    db.rollback()

                    return jsonify({
                        "success": False,
                        "action": "REFUS",
                        "raison": "Reservation sans emplacement."
                    }), 409

                cursor.execute("""
                    SELECT id, numero, niveau, statut
                    FROM parking_spots
                    WHERE numero = %s
                    LIMIT 1
                    FOR UPDATE
                """, (numero,))

                spot = cursor.fetchone()

                if not spot or spot["statut"] != "R\u00e9serv\u00e9e":

                    db.rollback()

                    return jsonify({
                        "success": False,
                        "action": "REFUS",
                        "raison": "La place reservee n'est plus disponible."
                    }), 409

                reservation_id = reservation["id"]
                etage = int(spot["niveau"])

            else:

                # -------------------------------------------------
                # VEHICULE SANS RESERVATION
                # Conserver la preference de place par etage.
                # -------------------------------------------------

                capteur_places = {
                    0: "P0-02",
                    1: "P1-03",
                    2: "P2-02"
                }

                numero_prefere = capteur_places.get(
                    etage_demande
                )

                cursor.execute("""
                    SELECT
                        ps.id,
                        ps.numero,
                        ps.niveau,
                        ps.statut
                    FROM parking_spots ps
                    WHERE ps.statut = 'Libre'
                      AND ps.niveau = %s
                      AND NOT EXISTS (
                          SELECT 1
                          FROM entree_autorisations ea
                          WHERE ea.parking_spot_id = ps.id
                            AND ea.statut = 'pending'
                            AND ea.expires_at > NOW()
                      )
                    ORDER BY
                        CASE
                            WHEN ps.numero = %s THEN 0
                            ELSE 1
                        END,
                        ps.numero
                    LIMIT 1
                    FOR UPDATE
                """, (
                    etage_demande,
                    numero_prefere or ""
                ))

                spot = cursor.fetchone()

                if not spot:

                    db.rollback()

                    return jsonify({
                        "success": False,
                        "action": "REFUS",
                        "plaque": matricule,
                        "raison": "Aucune place libre a cet etage."
                    }), 409

                etage = int(spot["niveau"])

            # -------------------------------------------------
            # GENERATION DU JETON TEMPORAIRE
            # -------------------------------------------------

            token = secrets.token_urlsafe(32)

            token_hash = hashlib.sha256(
                token.encode("utf-8")
            ).hexdigest()

            cursor.execute("""
                INSERT INTO entree_autorisations (
                    token_hash,
                    matricule,
                    parking_spot_id,
                    reservation_id,
                    etage,
                    poids,
                    statut,
                    expires_at
                )
                VALUES (
                    %s,
                    %s,
                    %s,
                    %s,
                    %s,
                    %s,
                    'pending',
                    DATE_ADD(NOW(), INTERVAL 90 SECOND)
                )
            """, (
                token_hash,
                matricule,
                spot["id"],
                reservation_id,
                etage,
                poids
            ))

            cursor.execute("""
                SELECT expires_at
                FROM entree_autorisations
                WHERE token_hash = %s
            """, (token_hash,))

            expiration = cursor.fetchone()["expires_at"]

        db.commit()

        return jsonify({
            "success": True,
            "action": "OUVRIR",
            "plaque": matricule,
            "token": token,
            "place": spot["numero"],
            "parking_spot_id": spot["id"],
            "etage": etage,
            "reservation": reservation_id is not None,
            "expires_at": expiration.isoformat()
        }), 200

    except Exception:
        db.rollback()
        raise

    finally:
        _liberer_verrou_plaque(db, lock_name)
        db.close()


# =========================================================
# 2. VALIDATION DEFINITIVE : ENREGISTREMENT DE L'ENTREE
# =========================================================

@app.route("/api/entree", methods=["POST"])
def enregistrer_entree():

    auth_error = _verifier_authentification_equipement()

    if auth_error:
        return auth_error

    try:
        data = request.get_json(silent=True) or {}

        matricule, poids, _ = (
            _normaliser_donnees_entree(data)
        )

        token = str(data.get("token", "")).strip()

        if not token or len(token) > 200:
            raise ValueError("Jeton d'entree manquant ou invalide.")

    except ValueError as error:
        return jsonify({
            "success": False,
            "error": str(error)
        }), 400

    _ensure_entry_authorizations_table()

    token_hash = hashlib.sha256(
        token.encode("utf-8")
    ).hexdigest()

    db = get_db()
    lock_name = None

    try:
        with db.cursor() as cursor:

            lock_name = _acquerir_verrou_plaque(
                cursor,
                matricule
            )

            if not lock_name:

                db.rollback()

                return jsonify({
                    "success": False,
                    "error": "Une autre operation est en cours pour cette plaque."
                }), 409

            # -------------------------------------------------
            # VALIDATION DU JETON
            # -------------------------------------------------

            cursor.execute("""
                SELECT
                    id,
                    matricule,
                    parking_spot_id,
                    reservation_id,
                    etage,
                    poids
                FROM entree_autorisations
                WHERE token_hash = %s
                  AND matricule = %s
                  AND statut = 'pending'
                  AND expires_at > NOW()
                LIMIT 1
                FOR UPDATE
            """, (
                token_hash,
                matricule
            ))

            autorisation = cursor.fetchone()

            if not autorisation:

                db.rollback()

                return jsonify({
                    "success": False,
                    "error": "Autorisation absente, expiree ou deja utilisee."
                }), 403

            # -------------------------------------------------
            # ANTI-DOUBLON
            # -------------------------------------------------

            cursor.execute("""
                SELECT id
                FROM stationnements
                WHERE matricule = %s
                  AND sortie IS NULL
                LIMIT 1
                FOR UPDATE
            """, (matricule,))

            if cursor.fetchone():

                db.rollback()

                return jsonify({
                    "success": False,
                    "error": "Vehicule deja stationne."
                }), 409


            # -------------------------------------------------
            # REVALIDATION DE LA LISTE NOIRE
            # -------------------------------------------------

            cursor.execute("""
                SELECT id, raison
                FROM liste_noire
                WHERE UPPER(plaque) = %s
                LIMIT 1
                FOR UPDATE
            """, (matricule,))

            interdiction = cursor.fetchone()

            if interdiction:

                cursor.execute("""
                    UPDATE entree_autorisations
                    SET statut = 'revoked'
                    WHERE id = %s
                      AND statut = 'pending'
                """, (autorisation["id"],))

                db.commit()

                return jsonify({
                    "success": False,
                    "action": "REFUS",
                    "plaque": matricule,
                    "raison": (
                        interdiction["raison"]
                        or "Vehicule sur liste noire."
                    )
                }), 403

            # -------------------------------------------------
            # REVALIDATION DU STATUT SUSPECT
            # -------------------------------------------------

            cursor.execute("""
                SELECT id, suspect, user_id
                FROM vehicules
                WHERE matricule = %s OR plaque = %s
                LIMIT 1
                FOR UPDATE
            """, (
                matricule,
                matricule
            ))

            vehicule_verifie = cursor.fetchone()

            if (
                not vehicule_verifie
                or vehicule_verifie.get("user_id") is None
            ):
                cursor.execute("""
                    UPDATE entree_autorisations
                    SET statut = 'revoked'
                    WHERE id = %s
                      AND statut = 'pending'
                """, (autorisation["id"],))

                db.commit()

                return jsonify({
                    "success": False,
                    "action": "REFUS",
                    "plaque": matricule,
                    "raison": "Véhicule sans propriétaire client enregistré."
                }), 403

            if int(vehicule_verifie["suspect"] or 0) == 1:

                cursor.execute("""
                    UPDATE entree_autorisations
                    SET statut = 'revoked'
                    WHERE id = %s
                      AND statut = 'pending'
                """, (autorisation["id"],))

                db.commit()

                return jsonify({
                    "success": False,
                    "action": "REFUS",
                    "plaque": matricule,
                    "raison": "Vehicule suspect."
                }), 403


            # -------------------------------------------------
            # VERROUILLAGE DE LA PLACE
            # -------------------------------------------------

            cursor.execute("""
                SELECT id, numero, niveau, statut
                FROM parking_spots
                WHERE id = %s
                LIMIT 1
                FOR UPDATE
            """, (
                autorisation["parking_spot_id"],
            ))

            spot = cursor.fetchone()

            if not spot:

                db.rollback()

                return jsonify({
                    "success": False,
                    "error": "Place introuvable."
                }), 409

            reservation_id = autorisation["reservation_id"]

            # -------------------------------------------------
            # REVALIDATION DE LA RESERVATION
            # -------------------------------------------------

            if reservation_id is not None:

                cursor.execute("""
                    SELECT
                        id,
                        plaque,
                        emplacement,
                        date_debut,
                        date_fin,
                        statut,
                        user_id
                    FROM reservations
                    WHERE id = %s
                    LIMIT 1
                    FOR UPDATE
                """, (reservation_id,))

                reservation = cursor.fetchone()

                reservation_invalide = (
                    not reservation
                    or reservation["statut"] != "confirm\u00e9e"
                    or str(
                        reservation["plaque"] or ""
                    ).strip().upper() != matricule
                    or reservation["emplacement"] != spot["numero"]
                    or reservation["user_id"] != vehicule_verifie["user_id"]
                    or reservation["date_fin"] is None
                    or reservation["date_fin"] < datetime.now()
                    or (
                        reservation["date_debut"] is not None
                        and reservation["date_debut"] > datetime.now()
                    )
                    or spot["statut"] != "R\u00e9serv\u00e9e"
                )

                if reservation_invalide:

                    db.rollback()

                    return jsonify({
                        "success": False,
                        "error": "La reservation ou sa place n'est plus valide."
                    }), 409

            else:

                if spot["statut"] != "Libre":

                    db.rollback()

                    return jsonify({
                        "success": False,
                        "error": "La place n'est plus libre."
                    }), 409

            # -------------------------------------------------
            # VEHICULE
            # -------------------------------------------------

            cursor.execute("""
                SELECT id, user_id
                FROM vehicules
                WHERE matricule = %s OR plaque = %s
                LIMIT 1
                FOR UPDATE
            """, (
                matricule,
                matricule
            ))

            vehicule = cursor.fetchone()

            if (
                not vehicule
                or vehicule.get("user_id") is None
                or vehicule["user_id"] != vehicule_verifie["user_id"]
            ):
                db.rollback()

                return jsonify({
                    "success": False,
                    "error": "Propriétaire du véhicule non vérifié."
                }), 403

            vehicle_id = vehicule["id"]

            cursor.execute("""
                UPDATE vehicules
                SET poids = %s,
                    matricule = COALESCE(matricule, %s),
                    plaque = COALESCE(plaque, %s)
                WHERE id = %s
            """, (
                poids,
                matricule,
                matricule,
                vehicle_id
            ))

            # -------------------------------------------------
            # OCCUPATION DE LA PLACE
            # -------------------------------------------------

            statut_attendu = (
                "R\u00e9serv\u00e9e"
                if reservation_id is not None
                else "Libre"
            )

            cursor.execute("""
                UPDATE parking_spots
                SET statut = 'Occup\u00e9e'
                WHERE id = %s
                  AND statut = %s
            """, (
                spot["id"],
                statut_attendu
            ))

            if cursor.rowcount != 1:

                db.rollback()

                return jsonify({
                    "success": False,
                    "error": "Impossible de confirmer l'occupation de la place."
                }), 409

            # -------------------------------------------------
            # CREATION DU STATIONNEMENT
            # -------------------------------------------------

            rfid = (
                "RFID-"
                + matricule
                + "-"
                + str(int(datetime.now().timestamp()))
            )

            cursor.execute("""
                INSERT INTO stationnements (
                    matricule,
                    vehicle_id,
                    parking_spot_id,
                    poids,
                    etage,
                    rfid_ticket,
                    reservation_id
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s)
            """, (
                matricule,
                vehicle_id,
                spot["id"],
                poids,
                int(spot["niveau"]),
                rfid,
                reservation_id
            ))

            stationnement_id = cursor.lastrowid

            # -------------------------------------------------
            # CONSOMMATION DU JETON
            # -------------------------------------------------

            cursor.execute("""
                UPDATE entree_autorisations
                SET statut = 'consumed',
                    consumed_at = NOW()
                WHERE id = %s
                  AND statut = 'pending'
            """, (
                autorisation["id"],
            ))

            if cursor.rowcount != 1:

                db.rollback()

                return jsonify({
                    "success": False,
                    "error": "Le jeton a deja ete consomme."
                }), 409

        db.commit()

        return jsonify({
            "success": True,
            "message": "Entree enregistree.",
            "stationnement_id": stationnement_id,
            "matricule": matricule,
            "place": spot["numero"],
            "etage": int(spot["niveau"]),
            "rfid": rfid,
            "reservation_id": reservation_id
        }), 200

    except Exception:
        db.rollback()
        raise

    finally:
        _liberer_verrou_plaque(db, lock_name)
        db.close()


@app.route("/api/sortie", methods=["POST"])
def enregistrer_sortie():
    data = request.get_json() or {}
    matricule = data.get("matricule", "").upper()
    if not matricule:
        return jsonify({"success": False, "error": "Matricule manquant"}), 400
    db = get_db()
    try:
        with db.cursor() as cursor:
            # Trouver stationnement actif
            cursor.execute("""
                SELECT * FROM stationnements 
                WHERE matricule=%s AND sortie IS NULL 
                ORDER BY entree DESC LIMIT 1
            """, (matricule,))
            stat = cursor.fetchone()
            if not stat:
                return jsonify({"success": False, "error": "Aucun stationnement actif"}), 404
            # Enregistrer l'heure de sortie
            cursor.execute("UPDATE stationnements SET sortie=NOW() WHERE id=%s", (stat["id"],))
            # ← LIBÉRER LA PLACE AUTOMATIQUEMENT
            cursor.execute("UPDATE parking_spots SET statut='Libre' WHERE id=%s", (stat["parking_spot_id"],))
        db.commit()
        return jsonify({
            "success": True,
            "message": f"Sortie enregistrée pour {matricule}",
            "place_liberee": stat["parking_spot_id"]
        })
    finally:
        db.close()

@app.route("/api/sortie/demande", methods=["POST"])
def demande_sortie():
    data = request.get_json() or {}
    uid = data.get("uid", "").strip().upper()
    etat_parking["sortie_demandee"] = True
    etat_parking["uid_sortie"] = uid
    return jsonify({"success": True})



# =========================================================
# CAPTEURS — ALERTES AUTO DEPUIS RASPI
# =========================================================

@app.route("/api/alerte/capteur", methods=["POST"])
def creer_alerte_capteur():
    """Appelé par le Raspi quand un capteur tombe offline."""
    data = request.get_json() or {}
    capteur_id  = data.get("capteur_id")
    capteur_nom = data.get("capteur_nom", "Inconnu")
    etage       = data.get("etage", 0)
    message     = data.get("message", f"Capteur {capteur_nom} hors ligne")
    niveau      = data.get("niveau", "Warning")

    db = get_db()
    try:
        with db.cursor() as cursor:
            # Vérifier qu'une alerte non résolue n'existe pas déjà
            cursor.execute("""
                SELECT id FROM alertes 
                WHERE type='Capteur' 
                AND capteur_nom=%s 
                AND resolue=0 
                LIMIT 1
            """, (capteur_nom,))
            existing = cursor.fetchone()
            if existing:
                return jsonify({"success": True, "message": "Alerte déjà existante", "id": existing["id"]})

            # Créer l'alerte
            cursor.execute("""
                INSERT INTO alertes 
                (type, message, niveau, source, capteur_nom, parking_level) 
                VALUES ('Capteur', %s, %s, 'Raspberry Pi', %s, %s)
            """, (message, niveau, capteur_nom, f"Étage {etage}"))

            alerte_id = cursor.lastrowid

            # Mettre à jour le statut du capteur dans la table capteurs
            if capteur_id:
                cursor.execute(
                    "UPDATE capteurs SET statut='offline' WHERE id=%s",
                    (capteur_id,)
                )

        db.commit()
        return jsonify({"success": True, "alerte_id": alerte_id})
    finally:
        db.close()


@app.route("/api/alerte/capteur/resoudre", methods=["POST"])
def resoudre_alerte_capteur():
    """Appelé par le Raspi quand le capteur revient online."""
    data = request.get_json() or {}
    capteur_id  = data.get("capteur_id")
    capteur_nom = data.get("capteur_nom", "")

    db = get_db()
    try:
        with db.cursor() as cursor:
            # Résoudre toutes les alertes non résolues pour ce capteur
            cursor.execute("""
                UPDATE alertes SET resolue=1 
                WHERE type='Capteur' AND capteur_nom=%s AND resolue=0
            """, (capteur_nom,))

            # Remettre le capteur online
            if capteur_id:
                cursor.execute(
                    "UPDATE capteurs SET statut='online' WHERE id=%s",
                    (capteur_id,)
                )

        db.commit()
        return jsonify({"success": True})
    finally:
        db.close()


@app.route("/api/capteur/statut", methods=["POST"])
def update_capteur_statut():
    """Met à jour le statut d'un capteur (online/offline)."""
    data = request.get_json() or {}
    capteur_id = data.get("capteur_id")
    statut     = data.get("statut", "online")

    if not capteur_id:
        return jsonify({"success": False, "error": "capteur_id manquant"}), 400

    db = get_db()
    try:
        with db.cursor() as cursor:
            cursor.execute(
                "UPDATE capteurs SET statut=%s WHERE id=%s",
                (statut, capteur_id)
            )
        db.commit()
        return jsonify({"success": True})
    finally:
        db.close()

if __name__ == "__main__":
    print("Smart Parking API v3.1 — HTTPS activé")
    app.run(
        host="0.0.0.0",
        port=5000,
        debug=True,
        ssl_context=("cert.pem", "key.pem")
    )