-- The tables of the support desk. Safe to run again: python backend/manage.py setup-db
-- Passwords, codes and reset links are kept only as one-way hashes. Rate-limit and security records keep a keyed
-- fingerprint (HMAC) of the e-mail address, not the address.

-- ---------------------------------------------------------------- accounts and signing in
CREATE TABLE IF NOT EXISTS accounts (
    id                  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email               text NOT NULL UNIQUE CHECK (email = lower(email)),
    password_hash       text NOT NULL,                     -- scrypt, never the password
    role                text NOT NULL DEFAULT 'customer' CHECK (role IN ('customer', 'emp')),
    language            text NOT NULL DEFAULT 'en' CHECK (language IN ('en', 'ms')),
    created_at          timestamptz NOT NULL DEFAULT now(),
    last_seen_at        timestamptz NOT NULL DEFAULT now(),
    password_changed_at timestamptz NOT NULL DEFAULT now()
);

-- an account being created: it exists only after the 6-digit code from the e-mail is typed
CREATE TABLE IF NOT EXISTS signups (
    id              text PRIMARY KEY,
    email           text NOT NULL,
    email_hash      text NOT NULL,
    password_hash   text NOT NULL,
    language        text NOT NULL CHECK (language IN ('en', 'ms')),
    ai_consent      boolean NOT NULL,
    code_hash       text NOT NULL,
    tries           int NOT NULL DEFAULT 0,
    used            boolean NOT NULL DEFAULT false,
    created_at      timestamptz NOT NULL DEFAULT now(),
    expires_at      timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS signups_by_email ON signups (email_hash, created_at);

-- every sign-in try, for "no more than N wrong passwords a minute"
CREATE TABLE IF NOT EXISTS login_attempts (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email_hash      text NOT NULL,
    succeeded       boolean NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS attempts_by_email ON login_attempts (email_hash, created_at);
CREATE INDEX IF NOT EXISTS attempts_by_time ON login_attempts (created_at);

-- forgot password: one row per request, counted per address even when no account has it
CREATE TABLE IF NOT EXISTS password_resets (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email_hash      text NOT NULL,
    account_id      bigint REFERENCES accounts(id) ON DELETE CASCADE,
    token_hash      text UNIQUE,                           -- empty when no account has the address
    created_at      timestamptz NOT NULL DEFAULT now(),
    expires_at      timestamptz NOT NULL,
    used_at         timestamptz
);
CREATE INDEX IF NOT EXISTS resets_by_email ON password_resets (email_hash, created_at);

-- signed-in browsers. Signing out ends the row, so the back button cannot reopen a signed-in page.
CREATE TABLE IF NOT EXISTS sessions (
    token_hash      text PRIMARY KEY,
    account_id      bigint NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    created_at      timestamptz NOT NULL DEFAULT now(),
    last_seen_at    timestamptz NOT NULL DEFAULT now(),
    ended_at        timestamptz
);
CREATE INDEX IF NOT EXISTS sessions_by_account ON sessions (account_id);

-- ---------------------------------------------------------------- privacy notice and consent (PDPA)
CREATE TABLE IF NOT EXISTS notices (
    version         text PRIMARY KEY,
    body            text NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now()
);

-- proof that the notice was shown when the account was created
CREATE TABLE IF NOT EXISTS acknowledgements (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    account_id      bigint NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    notice_version  text NOT NULL REFERENCES notices(version),
    language        text NOT NULL CHECK (language IN ('en', 'ms')),
    recorded_at     timestamptz NOT NULL DEFAULT now()
);

-- consent to the AI chat: separate, never ticked in advance, can be withdrawn
CREATE TABLE IF NOT EXISTS consents (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    account_id      bigint NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    purpose         text NOT NULL CHECK (purpose = 'ai_chat'),
    notice_version  text NOT NULL REFERENCES notices(version),
    language        text NOT NULL CHECK (language IN ('en', 'ms')),
    given_at        timestamptz NOT NULL DEFAULT now(),
    withdrawn_at    timestamptz
);
CREATE INDEX IF NOT EXISTS consents_by_account ON consents (account_id, id);

-- ---------------------------------------------------------------- support requests
CREATE TABLE IF NOT EXISTS cases (
    id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    account_id        bigint NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    order_id          text,
    request           text NOT NULL,                        -- screened: IC, card and passport numbers removed
    category          text,
    urgency           text,
    sentiment         text,
    refund_requested  boolean,
    summary           text,
    route             text NOT NULL CHECK (route IN ('chat', 'ack', 'auto', 'staff')),
    status            text NOT NULL CHECK (status IN ('answered', 'sending', 'sent', 'follow_up', 'pending',
                                                      'approved', 'edited', 'closed', 'rejected')),
    reasons           jsonb NOT NULL DEFAULT '[]',
    agent_log         jsonb NOT NULL DEFAULT '[]',
    draft             text NOT NULL DEFAULT '',             -- what the agent wrote
    ack_text          text NOT NULL DEFAULT '',             -- the acknowledgement e-mailed automatically
    final_reply       text NOT NULL DEFAULT '',             -- what the customer received
    delivery          text NOT NULL DEFAULT '',
    note              text NOT NULL DEFAULT '',
    claimed_by        bigint REFERENCES accounts(id) ON DELETE SET NULL,
    claimed_at        timestamptz,
    decided_by        bigint REFERENCES accounts(id) ON DELETE SET NULL,   -- empty: done by the agent
    created_at        timestamptz NOT NULL DEFAULT now(),
    decided_at        timestamptz
);
CREATE INDEX IF NOT EXISTS cases_by_account ON cases (account_id, created_at);
CREATE INDEX IF NOT EXISTS cases_by_status ON cases (status, created_at);
CREATE INDEX IF NOT EXISTS cases_by_decided ON cases (decided_at);

-- ---------------------------------------------------------------- security log
CREATE TABLE IF NOT EXISTS access_log (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email_hash      text NOT NULL,
    event           text NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS log_by_email ON access_log (email_hash, created_at);
