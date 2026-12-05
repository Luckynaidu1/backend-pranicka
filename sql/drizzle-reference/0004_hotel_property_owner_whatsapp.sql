-- Owner WhatsApp numbers for check-in / check-out alerts (per property, max 2).
-- Uses a side table so roles that cannot ALTER hotel_properties can still apply this script.
CREATE TABLE IF NOT EXISTS hotel_property_owner_notify (
  property_id uuid PRIMARY KEY
    REFERENCES hotel_properties(id) ON DELETE CASCADE,
  whatsapp_primary varchar(32) NOT NULL DEFAULT '',
  whatsapp_secondary varchar(32) NOT NULL DEFAULT '',
  updated_at timestamptz NOT NULL DEFAULT now()
);