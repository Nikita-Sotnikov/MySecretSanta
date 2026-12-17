import os
import secrets
import sqlite3
from contextlib import closing
from datetime import date
from hashlib import sha256
from pathlib import Path

from flask import Flask, abort, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from draw import draw

app = Flask(__name__)
app.config.update(MAX_CONTENT_LENGTH=64000, SESSION_COOKIE_SAMESITE="Lax")
root = Path(__file__).resolve().parent
database = os.environ.get("SANTA_DB", root / "santa.sqlite3")


def connect():
    db = sqlite3.connect(database)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


with closing(connect()) as db, db:
    db.executescript((root / "schema.sql").read_text(encoding="utf-8"))
    db.execute("INSERT OR IGNORE INTO settings VALUES (1, ?)", (secrets.token_hex(32),))
    app.secret_key = db.execute("SELECT secret FROM settings WHERE id = 1").fetchone()[0]


@app.before_request
def prepare():
    if request.endpoint == "static":
        return
    g.db = connect()
    g.user = session.get("user")
    if "token" not in session:
        session["token"] = secrets.token_hex(16)
    if request.method == "POST" and request.form.get("token") != session["token"]:
        abort(400, "Обнови страницу и попробуй снова.")


@app.teardown_request
def finish(error):
    if "db" in g:
        g.db.close()


@app.errorhandler(400)
@app.errorhandler(403)
@app.errorhandler(404)
@app.errorhandler(409)
@app.errorhandler(413)
def problem(error):
    messages = {403: "Нет доступа к этой игре.", 404: "Страница не найдена.",
                413: "Слишком большой объём данных."}
    return render_template("error.html", message=messages.get(error.code, error.description)), error.code


@app.route("/")
def home():
    games = g.db.execute("""
        SELECT games.* FROM games JOIN members ON games.id = members.game
        WHERE members.user = ? ORDER BY games.id DESC
    """, (g.user,)).fetchall()
    return render_template("home.html", games=games)


@app.route("/account/<mode>", methods=["GET", "POST"])
def account(mode):
    if mode not in ("login", "register"):
        abort(404)
    code = request.args.get("invite")
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        password = request.form.get("password", "")
        user = g.db.execute("SELECT * FROM users WHERE name = ?", (name,)).fetchone()
        if mode == "register":
            if not 1 <= len(name) <= 32 or not 8 <= len(password) <= 128:
                abort(400, "Укажи имя до 32 символов и пароль от 8 до 128 символов.")
            with g.db:
                result = g.db.execute(
                    "INSERT OR IGNORE INTO users (name, password_hash) VALUES (?, ?)",
                    (name, generate_password_hash(password))
                )
            if not result.rowcount:
                flash("Это имя уже занято. Выбери другое или войди.")
                return redirect(request.url)
            user_id = result.lastrowid
        elif user and check_password_hash(user["password_hash"], password):
            user_id = user["id"]
        else:
            flash("Проверь имя и пароль.")
            return redirect(request.url)

        session.clear()
        session.update(user=user_id, name=name)
        if code:
            return redirect(url_for("invite", code=code))
        return redirect(url_for("create" if request.args.get("create") else "home"))
    return render_template("account.html", register=mode == "register")


@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))


@app.route("/create", methods=["GET", "POST"])
def create():
    if not g.user:
        return redirect(url_for("account", mode="register", create=1))
    today = date.today()
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        budget = request.form.get("budget", type=int)
        try:
            day = date.fromisoformat(request.form.get("day", ""))
        except ValueError:
            abort(400, "Укажи дату обмена.")
        if not 1 <= len(title) <= 70 or not budget or not 1 <= budget <= 1000000 or day < today:
            abort(400, "Проверь название, бюджет и дату обмена.")
        with g.db:
            game_id = g.db.execute("""
                INSERT INTO games (title, owner, budget, day, code) VALUES (?, ?, ?, ?, ?)
            """, (title, g.user, budget, day.isoformat(), secrets.token_urlsafe(16))).lastrowid
            add_member(game_id)
        return redirect(url_for("game", game_id=game_id))
    return render_template("create.html", today=today)


def add_member(game_id):
    g.db.execute("INSERT INTO members (game, user) VALUES (?, ?)", (game_id, g.user))


@app.route("/invite/<code>", methods=["GET", "POST"])
def invite(code):
    with g.db:
        if request.method == "POST":
            g.db.execute("BEGIN IMMEDIATE")
        party = g.db.execute("SELECT * FROM games WHERE code = ?", (code,)).fetchone()
        if not party:
            abort(404)
        game_id = party["id"]
        if g.db.execute("SELECT 1 FROM members WHERE game = ? AND user = ?", (game_id, g.user)).fetchone():
            return redirect(url_for("game", game_id=game_id))
        if request.method == "POST" and g.user and not party["drawn"]:
            if g.db.execute("SELECT COUNT(*) FROM members WHERE game = ?", (game_id,)).fetchone()[0] >= 100:
                abort(400, "В игре уже 100 участников.")
            add_member(game_id)
            return redirect(url_for("game", game_id=game_id))
    return render_template("invite.html", party=party)


@app.route("/game/<int:game_id>", methods=["GET", "POST"])
def game(game_id):
    with g.db:
        g.db.execute("BEGIN IMMEDIATE" if request.method == "POST" else "BEGIN")
        party = g.db.execute("SELECT * FROM games WHERE id = ?", (game_id,)).fetchone()
        if not party:
            abort(404)
        members = g.db.execute("""
            SELECT users.id, users.name FROM members JOIN users ON members.user = users.id
            WHERE game = ? ORDER BY users.id
        """, (game_id,)).fetchall()
        names = {member["id"]: member["name"] for member in members}
        if g.user not in names:
            abort(403)
        game_key = sha256(party["code"].encode()).hexdigest()
        exclusions = g.db.execute(
            "SELECT first, second FROM exclusions WHERE game = ?", (game_id,)
        )
        pairs = {tuple(row) for row in exclusions}
        draw_state = sha256(str((sorted(names), sorted(pairs))).encode()).hexdigest()
        if request.method == "POST":
            if request.form.get("game_key") != game_key:
                abort(409, "Страница устарела. Открой игру заново из списка игр.")
            if request.form.get("action") == "save":
                wishes = request.form.get("wishes", "").replace("\r\n", "\n").replace("\r", "\n").strip()
                if len(wishes) > 3000:
                    abort(400, "Вишлист должен помещаться в 3000 символов.")
                g.db.execute("UPDATE members SET wishes = ? WHERE game = ? AND user = ?",
                             (wishes, game_id, g.user))
                flash("Вишлист сохранён.")
            elif g.user == party["owner"] and not party["drawn"]:
                if request.form.get("action") == "draw" and request.form.get("draw_state") != draw_state:
                    flash("Участники или исключения изменились. Проверь обновлённый список и подтверди жеребьёвку ещё раз.")
                else:
                    organize(game_id, names, pairs)
            else:
                abort(403)
            return redirect(url_for("game", game_id=game_id))

        me = g.db.execute("SELECT * FROM members WHERE game = ? AND user = ?", (game_id, g.user)).fetchone()
        recipient = g.db.execute("SELECT * FROM members WHERE game = ? AND user = ?",
                                 (game_id, me["recipient"])).fetchone()
    return render_template("game.html", party=party, names=names, pairs=sorted(pairs),
                           game_key=game_key, draw_state=draw_state,
                           me=me, recipient=recipient, owner=g.user == party["owner"])


@app.post("/game/<int:game_id>/delete")
def delete_game(game_id):
    with g.db:
        g.db.execute("BEGIN IMMEDIATE")
        party = g.db.execute("SELECT * FROM games WHERE id = ?", (game_id,)).fetchone()
        if not party or request.form.get("confirm") != party["code"]:
            abort(404)
        if g.user != party["owner"]:
            abort(403)
        g.db.execute("DELETE FROM exclusions WHERE game = ?", (game_id,))
        g.db.execute("DELETE FROM members WHERE game = ?", (game_id,))
        g.db.execute("DELETE FROM games WHERE id = ?", (game_id,))
    flash(f"Игра «{party['title']}» удалена.")
    return redirect(url_for("home"))


def organize(game_id, names, pairs):
    action = request.form.get("action")
    if action in ("exclude", "allow"):
        first = request.form.get("first", type=int)
        second = request.form.get("second", type=int)
        if first not in names or second not in names or first == second:
            flash("Выбери двух разных участников.")
            return
        a, b = sorted((first, second))
        if action == "exclude":
            g.db.execute("INSERT OR IGNORE INTO exclusions VALUES (?, ?, ?)", (game_id, a, b))
        else:
            g.db.execute("DELETE FROM exclusions WHERE game = ? AND first = ? AND second = ?",
                         (game_id, a, b))
    elif action == "draw":
        if len(names) < 3:
            flash("Для жеребьёвки нужно хотя бы три участника.")
            return
        result = draw(names, pairs)
        if result is None:
            flash("Распределить подарки не получилось. Убери часть исключений или пригласи ещё друзей.")
            return
        for giver, recipient in result.items():
            g.db.execute("UPDATE members SET recipient = ? WHERE game = ? AND user = ?",
                         (recipient, game_id, giver))
        g.db.execute("UPDATE games SET drawn = 1 WHERE id = ?", (game_id,))
    else:
        abort(400, "Неизвестное действие.")


if __name__ == "__main__":
    app.run(port=8080)
