-- Add a column to record which WhatsApp provider was used for messages
ALTER TABLE notification_logs ADD COLUMN IF NOT EXISTS whatsapp_provider TEXT;
