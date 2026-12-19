-- the webhook belongs to the production database: a copy must not
-- disconnect it, nor accept its events
UPDATE ir_mail_server
   SET ahasend_webhook_id = NULL,
       ahasend_webhook_secret = NULL;
