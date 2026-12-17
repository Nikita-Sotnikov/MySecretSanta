CREATE TABLE IF NOT EXISTS settings (
    id INTEGER PRIMARY KEY,
    secret TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS games (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    owner INTEGER NOT NULL REFERENCES users,
    budget INTEGER NOT NULL,
    day TEXT NOT NULL,
    code TEXT UNIQUE NOT NULL,
    drawn INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS members (
    game INTEGER REFERENCES games,
    user INTEGER REFERENCES users,
    wishes TEXT NOT NULL DEFAULT '',
    recipient INTEGER,
    PRIMARY KEY (game, user),
    UNIQUE (game, recipient),
    FOREIGN KEY (game, recipient) REFERENCES members(game, user),
    CHECK (user != recipient)
);

CREATE TABLE IF NOT EXISTS exclusions (
    game INTEGER,
    first INTEGER,
    second INTEGER,
    PRIMARY KEY (game, first, second),
    CHECK (first < second),
    FOREIGN KEY (game, first) REFERENCES members(game, user),
    FOREIGN KEY (game, second) REFERENCES members(game, user)
);
