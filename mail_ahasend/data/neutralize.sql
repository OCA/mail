-- a copy must not act on the production AhaSend account
UPDATE ir_mail_server
   SET ahasend_api_key = NULL;
