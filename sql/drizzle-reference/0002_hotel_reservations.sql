-- Parent reservation (multi-room) + room allocation rows on hotel_bookings.

CREATE TABLE IF NOT EXISTS "hotel_reservations" (
  "id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
  "property_id" uuid NOT NULL,
  "external_id" varchar(64) NOT NULL,
  "primary_guest_id" uuid NOT NULL,
  "check_in" date NOT NULL,
  "check_out" date NOT NULL,
  "nights" integer NOT NULL,
  "status" "hotel_booking_status" DEFAULT 'confirmed' NOT NULL,
  "source" varchar(32) DEFAULT 'walk_in' NOT NULL,
  "booking_date" date NOT NULL,
  "subtotal_amount" numeric(12, 2) NOT NULL,
  "discount_amount" numeric(12, 2) DEFAULT '0' NOT NULL,
  "tax_amount" numeric(12, 2) DEFAULT '0' NOT NULL,
  "total_amount" numeric(12, 2) NOT NULL,
  "advance_paid" numeric(12, 2) DEFAULT '0' NOT NULL,
  "payment_reference" varchar(64),
  "payment_notes" text,
  "created_at" timestamptz DEFAULT now() NOT NULL,
  "updated_at" timestamptz DEFAULT now() NOT NULL
);

ALTER TABLE "hotel_bookings"
  ADD COLUMN IF NOT EXISTS "reservation_id" uuid;

ALTER TABLE "hotel_bookings"
  ADD COLUMN IF NOT EXISTS "adults_count" integer;

ALTER TABLE "hotel_bookings"
  ADD COLUMN IF NOT EXISTS "children_count" integer;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname = 'hotel_reservations_property_id_hotel_properties_id_fk'
  ) THEN
    ALTER TABLE "hotel_reservations"
      ADD CONSTRAINT "hotel_reservations_property_id_hotel_properties_id_fk"
      FOREIGN KEY ("property_id") REFERENCES "public"."hotel_properties"("id") ON DELETE cascade;
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname = 'hotel_reservations_primary_guest_id_hotel_guests_id_fk'
  ) THEN
    ALTER TABLE "hotel_reservations"
      ADD CONSTRAINT "hotel_reservations_primary_guest_id_hotel_guests_id_fk"
      FOREIGN KEY ("primary_guest_id") REFERENCES "public"."hotel_guests"("id") ON DELETE restrict;
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname = 'hotel_bookings_reservation_id_hotel_reservations_id_fk'
  ) THEN
    ALTER TABLE "hotel_bookings"
      ADD CONSTRAINT "hotel_bookings_reservation_id_hotel_reservations_id_fk"
      FOREIGN KEY ("reservation_id") REFERENCES "public"."hotel_reservations"("id") ON DELETE cascade;
  END IF;
END $$;

CREATE UNIQUE INDEX IF NOT EXISTS "hotel_reservations_prop_external_uidx"
  ON "hotel_reservations" USING btree ("property_id", "external_id");