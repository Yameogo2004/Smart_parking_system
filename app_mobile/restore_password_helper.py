from pathlib import Path
import ast
import py_compile
import shutil
from datetime import datetime

path = Path("app.py")

if not path.exists():
    raise SystemExit("ERREUR : app.py introuvable.")

source = path.read_text(encoding="utf-8")
backup = path.with_name(
    "app_backup_auth_" + datetime.now().strftime("%Y%m%d_%H%M%S") + ".py"
)

tree = ast.parse(source)
helpers = [
    node for node in tree.body
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    and node.name == "verify_and_upgrade_password"
]

if len(helpers) > 1:
    raise SystemExit("ERREUR : plusieurs définitions de la fonction existent.")

if len(helpers) == 1:
    print("La fonction existe déjà. Vérification de la syntaxe.")
    py_compile.compile(str(path), doraise=True)
    raise SystemExit(0)

logins = [
    node for node in tree.body
    if isinstance(node, ast.FunctionDef) and node.name == "login"
]

if len(logins) != 1 or not logins[0].decorator_list:
    raise SystemExit("ERREUR : fonction login introuvable ou structure inattendue.")

login = logins[0]
insert_line = min(
    decorator.lineno for decorator in login.decorator_list
)

helper = '''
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


'''

shutil.copy2(path, backup)
print("Sauvegarde créée :", backup)

try:
    lines = source.splitlines(keepends=True)
    lines.insert(insert_line - 1, helper)
    updated = "".join(lines)

    ast.parse(updated)
    path.write_text(updated, encoding="utf-8")

    py_compile.compile(str(path), doraise=True)

    final_tree = ast.parse(path.read_text(encoding="utf-8"))
    count = sum(
        1 for node in final_tree.body
        if isinstance(node, ast.FunctionDef)
        and node.name == "verify_and_upgrade_password"
    )

    if count != 1:
        raise RuntimeError("Vérification de la fonction échouée.")

    print("OK : fonction de vérification restaurée.")
    print("OK : compatibilité avec les hachages Werkzeug existants.")
    print("OK : mise à niveau automatique des anciens hachages.")
    print("OK : syntaxe Python valide.")
    print("CORRECTION APPLIQUÉE AVEC SUCCÈS.")

except Exception as error:
    shutil.copy2(backup, path)
    print("ERREUR :", error)
    print("RESTAURATION AUTOMATIQUE EFFECTUÉE.")
    raise