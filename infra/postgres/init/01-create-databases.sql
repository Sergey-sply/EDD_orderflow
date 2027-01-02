\set ON_ERROR_STOP on

\getenv order_name ORDER_DB__NAME
\getenv order_user ORDER_DB__USER
\getenv order_password ORDER_DB__PASSWORD
\getenv inventory_name INVENTORY_DB__NAME
\getenv inventory_user INVENTORY_DB__USER
\getenv inventory_password INVENTORY_DB__PASSWORD
\getenv payment_name PAYMENT_DB__NAME
\getenv payment_user PAYMENT_DB__USER
\getenv payment_password PAYMENT_DB__PASSWORD

CREATE ROLE :"order_user"
    LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
    PASSWORD :'order_password';

CREATE ROLE :"inventory_user"
    LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
    PASSWORD :'inventory_password';

CREATE ROLE :"payment_user"
    LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
    PASSWORD :'payment_password';

CREATE DATABASE :"order_name" OWNER :"order_user";
CREATE DATABASE :"inventory_name" OWNER :"inventory_user";
CREATE DATABASE :"payment_name" OWNER :"payment_user";

REVOKE CONNECT ON DATABASE :"order_name" FROM PUBLIC;
REVOKE CONNECT ON DATABASE :"inventory_name" FROM PUBLIC;
REVOKE CONNECT ON DATABASE :"payment_name" FROM PUBLIC;

GRANT CONNECT ON DATABASE :"order_name" TO :"order_user";
GRANT CONNECT ON DATABASE :"inventory_name" TO :"inventory_user";
GRANT CONNECT ON DATABASE :"payment_name" TO :"payment_user";

REVOKE CONNECT ON DATABASE postgres FROM PUBLIC;
REVOKE CONNECT ON DATABASE template1 FROM PUBLIC;
