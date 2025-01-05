BEGIN;

CREATE TABLE alembic_version (
    version_num VARCHAR(32) NOT NULL, 
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

-- Running upgrade  -> 9828a9a76a44

CREATE TYPE admintype AS ENUM ('supper_admin', 'regular_admin');

CREATE TABLE admin_users (
    id UUID NOT NULL, 
    first_name VARCHAR(50) NOT NULL, 
    last_name VARCHAR(50) NOT NULL, 
    email VARCHAR(100) NOT NULL, 
    password VARCHAR(128) NOT NULL, 
    location VARCHAR(100) NOT NULL, 
    photo_url VARCHAR(250), 
    phone VARCHAR(20), 
    role admintype NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now(), 
    deleted_at TIMESTAMP WITH TIME ZONE, 
    PRIMARY KEY (id)
);

COMMENT ON COLUMN admin_users.first_name IS 'User''s first name.';

COMMENT ON COLUMN admin_users.last_name IS 'User''s last name.';

COMMENT ON COLUMN admin_users.email IS 'Unique user email address.';

COMMENT ON COLUMN admin_users.password IS 'Hashed user password.';

COMMENT ON COLUMN admin_users.location IS 'User''s location.';

COMMENT ON COLUMN admin_users.photo_url IS 'Optional photo URL for the user.';

COMMENT ON COLUMN admin_users.phone IS 'Optional phone number.';

COMMENT ON COLUMN admin_users.role IS 'User role. Default is ''buyer''.';

COMMENT ON COLUMN admin_users.deleted_at IS 'Soft delete timestamp.';

CREATE UNIQUE INDEX ix_admin_users_email ON admin_users (email);

CREATE TYPE roletype AS ENUM ('merchant', 'buyer', 'admin');

CREATE TABLE users (
    id UUID NOT NULL, 
    first_name VARCHAR(50) NOT NULL, 
    last_name VARCHAR(50) NOT NULL, 
    email VARCHAR(100) NOT NULL, 
    hashed_password VARCHAR(128) NOT NULL, 
    location VARCHAR(100) NOT NULL, 
    photo_url VARCHAR(250), 
    phone VARCHAR(20), 
    store_name VARCHAR(100), 
    role roletype NOT NULL, 
    is_active BOOLEAN NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now(), 
    deleted_at TIMESTAMP WITH TIME ZONE, 
    PRIMARY KEY (id)
);

COMMENT ON COLUMN users.first_name IS 'User''s first name.';

COMMENT ON COLUMN users.last_name IS 'User''s last name.';

COMMENT ON COLUMN users.email IS 'Unique user email address.';

COMMENT ON COLUMN users.hashed_password IS 'Hashed user password.';

COMMENT ON COLUMN users.location IS 'User''s location.';

COMMENT ON COLUMN users.photo_url IS 'Optional photo URL for the user.';

COMMENT ON COLUMN users.phone IS 'Optional phone number.';

COMMENT ON COLUMN users.store_name IS 'Optional store name for sellers.';

COMMENT ON COLUMN users.role IS 'User role. Default is ''buyer''.';

COMMENT ON COLUMN users.is_active IS 'Indicates if the user is active.';

COMMENT ON COLUMN users.deleted_at IS 'Soft delete timestamp.';

CREATE UNIQUE INDEX ix_users_email ON users (email);

CREATE TYPE storestatus AS ENUM ('ACTIVE', 'INACTIVE', 'SUSPENDED');

CREATE TABLE stores (
    id UUID NOT NULL, 
    store_name VARCHAR(100) NOT NULL, 
    description TEXT, 
    owner_id UUID NOT NULL, 
    logo_url VARCHAR(255), 
    store_status storestatus NOT NULL, 
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(owner_id) REFERENCES users (id), 
    UNIQUE (store_name)
);

COMMENT ON COLUMN stores.store_name IS 'Store name, must be unique.';

COMMENT ON COLUMN stores.description IS 'Optional store description.';

COMMENT ON COLUMN stores.owner_id IS 'Links to the User who owns the store.';

COMMENT ON COLUMN stores.logo_url IS 'Optional logo URL.';

COMMENT ON COLUMN stores.store_status IS 'Store status (active/inactive/suspended).';

COMMENT ON COLUMN stores.created_at IS 'Store creation timestamp.';

COMMENT ON COLUMN stores.updated_at IS 'Store update timestamp.';

CREATE INDEX idx_stores_owner ON stores (owner_id);

CREATE INDEX idx_stores_status ON stores (store_status);

INSERT INTO alembic_version (version_num) VALUES ('9828a9a76a44') RETURNING alembic_version.version_num;

COMMIT;

