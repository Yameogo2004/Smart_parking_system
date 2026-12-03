
# 🔐 Smart Parking — Application de la cryptographie à la sécurité d'un système intelligent de stationnement

**Projet académique — Module de Cryptographie**  
**ENSA Tétouan | Maroc**

## 1. Présentation du projet

Ce projet consiste à appliquer les concepts et mécanismes de la cryptographie à un système intelligent de gestion de stationnement (*Smart Parking*).

L'objectif principal est d'étudier et de mettre en œuvre des solutions cryptographiques permettant de sécuriser les communications entre une application mobile, un serveur backend et les différents composants du système.

Au-delà du développement fonctionnel de l'application, ce travail met particulièrement l'accent sur la confidentialité des données, leur intégrité, l'authentification des utilisateurs et la protection des échanges contre les manipulations non autorisées.

## 2. Problématique

Dans une application connectée telle qu'un système de stationnement intelligent, plusieurs informations sensibles circulent entre les utilisateurs, le serveur et les équipements IoT :

- Identifiants et informations d'authentification.
- Données personnelles des utilisateurs.
- Informations relatives aux véhicules.
- Réservations et paiements.
- Commandes destinées aux équipements connectés.

Une interception ou une modification de ces échanges pourrait compromettre la sécurité du système.

**Problématique :**

Comment appliquer les mécanismes cryptographiques pour garantir la confidentialité, l'intégrité et l'authenticité des échanges dans une application intelligente de stationnement ?

## 3. Objectifs de sécurité

Le travail vise à mettre en œuvre plusieurs propriétés fondamentales de la sécurité informatique :

- **Confidentialité :** empêcher la lecture des données par des personnes non autorisées.
- **Intégrité :** détecter toute modification non autorisée des données.
- **Authentification :** vérifier l'identité des utilisateurs et des équipements.
- **Contrôle d'accès :** limiter l'accès aux ressources selon les autorisations.
- **Protection des communications :** sécuriser les échanges entre les différents composants.

## 4. Architecture technique

Le projet repose sur une architecture composée de plusieurs éléments :

| Composant | Technologie |
|---|---|
| Application mobile | Flutter / Dart |
| Serveur backend | Python / Flask |
| Base de données | MySQL |
| Reconnaissance des plaques | Python / PyTorch |
| Cryptographie symétrique | AES-256-GCM |
| Cryptographie asymétrique | RSA-OAEP-SHA256 |
| Authentification | JWT / HS256 |
| Transport sécurisé | HTTPS / TLS |
| Système embarqué | Arduino / ESP32 / Raspberry Pi |

## 5. Mécanismes cryptographiques implémentés

### 5.1. Chiffrement symétrique : AES-256-GCM

AES-256-GCM est utilisé pour protéger les données applicatives échangées entre le client mobile et le serveur.

Ses principales propriétés sont :

- Chiffrement avec une clé de 256 bits.
- Confidentialité des données.
- Vérification de l'intégrité.
- Authentification des données chiffrées grâce au tag GCM.
- Utilisation d'un nonce pour chaque chiffrement.

### 5.2. Chiffrement asymétrique : RSA-OAEP-SHA256

RSA est utilisé pour protéger la clé AES.

Le mécanisme RSA-OAEP avec SHA-256 permet de chiffrer la clé symétrique à l'aide de la clé publique du serveur.

Seul le serveur disposant de la clé privée correspondante peut récupérer cette clé AES.

### 5.3. Architecture hybride AES + RSA

L'association des deux algorithmes permet de bénéficier des avantages de la cryptographie symétrique et asymétrique.

**Déroulement d'un échange sécurisé :**

1. Le client récupère la clé publique du serveur.
2. Le client génère une clé AES.
3. Les données applicatives sont chiffrées avec AES-256-GCM.
4. La clé AES est chiffrée avec RSA-OAEP-SHA256.
5. Le serveur récupère la clé AES à l'aide de sa clé privée.
6. Le serveur déchiffre les données reçues.
7. Après traitement, la réponse est également chiffrée avec AES-256-GCM.

### 5.4. Authentification avec JWT

Le système utilise JSON Web Token (JWT) pour gérer l'authentification et l'autorisation des utilisateurs.

Caractéristiques :

- Signature avec HMAC-SHA256 (HS256).
- Durée de validité configurée à 2 heures.
- Vérification de la signature côté serveur.
- Contrôle des autorisations avant l'accès aux routes protégées.

### 5.5. Sécurisation du transport avec HTTPS/TLS

HTTPS/TLS protège les communications réseau entre le client et le serveur.

Il apporte notamment :

- La confidentialité des communications.
- L'intégrité des données transportées.
- L'authentification du serveur selon la configuration des certificats.

### 5.6. Sécurisation des équipements IoT

Les communications liées au contrôle d'accès au parking disposent également de mécanismes de protection :

- Authentification des équipements par clé API.
- Autorisations temporaires.
- Jetons à usage unique.
- Expiration automatique des autorisations.
- Révocation des autorisations en cas de refus d'accès.

## 6. Architecture globale de sécurité

```text
             APPLICATION MOBILE
                    |
                    |
              HTTPS / TLS
                    |
                    v
          +---------------------+
          |  CHIFFREMENT AES    |
          |      AES-256-GCM    |
          +---------------------+
                    |
                    v
          +---------------------+
          | PROTECTION CLE AES  |
          |   RSA-OAEP-SHA256   |
          +---------------------+
                    |
                    v
             SERVEUR FLASK
                    |
          +---------------------+
          |  AUTHENTIFICATION   |
          |      JWT / HS256    |
          +---------------------+
                    |
                    v
             TRAITEMENT API
                    |
                    v
              BASE MYSQL
                    |
                    |
             SYSTEME IoT
                    |
          +---------+---------+
          |         |         |
        ESP32    ARDUINO   RASPBERRY PI
```

## 7. Organisation du dépôt

```text
Smart_parking_system/
│
├── app_mobile/
│   ├── lib/
│   │   ├── core/
│   │   │   └── security/
│   │   ├── data/
│   │   │   └── service/
│   │   ├── providers/
│   │   ├── screens/
│   │   └── widgets/
│   │
│   ├── app.py
│   ├── rsa_key_manager.py
│   └── pubspec.yaml
│
├── cnn-plaque/
│   └── ...
│
├── raspberry-pi/
│   └── ...
│
├── ESP 32/
│   └── ...
│
├── Arduino/
│   └── ...
│
└── README.md
```

## 8. Technologies et bibliothèques

- Flutter et Dart pour l'application mobile.
- Python et Flask pour le backend.
- MySQL pour la persistance des données.
- PyCryptodome / bibliothèques cryptographiques utilisées dans le backend.
- Cryptography et PointyCastle pour les opérations cryptographiques côté Flutter.
- JWT pour l'authentification.
- HTTPS/TLS pour la sécurisation du transport.

## 9. Tests et vérifications

Les mécanismes de sécurité peuvent être étudiés à travers plusieurs scénarios :

1. Vérification du chiffrement et du déchiffrement AES-256-GCM.
2. Vérification de la protection de la clé AES par RSA-OAEP-SHA256.
3. Vérification de l'intégrité des messages chiffrés.
4. Vérification de l'authentification JWT.
5. Contrôle des routes nécessitant une authentification.
6. Observation des communications HTTPS/TLS.
7. Vérification du contrôle d'accès des équipements IoT.
8. Étude du comportement du système face aux requêtes non autorisées.

## 10. Conclusion

Ce projet constitue une mise en pratique des concepts étudiés dans le module de Cryptographie.

À travers un système intelligent de stationnement, il permet d'illustrer l'utilisation complémentaire du chiffrement symétrique, du chiffrement asymétrique, des mécanismes d'authentification et des protocoles de communication sécurisés.

L'association d'AES-256-GCM, RSA-OAEP-SHA256, JWT et HTTPS/TLS permet de construire une architecture de sécurité adaptée aux échanges entre une application mobile, un serveur et des équipements connectés.

**Projet académique — Module de Cryptographie | ENSA Tétouan**
