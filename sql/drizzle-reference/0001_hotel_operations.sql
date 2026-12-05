CREATE TYPE "public"."hotel_room_status" AS ENUM(
  'available',
  'occupied',
  'reserved',
  'dirty',
  'cleaning',
  'inspection',
  'maintenance'
);
CREATE TYPE "public"."hotel_booking_status" AS ENUM(
  'pending',
  'confirmed',
  'checked_in',
  'checked_out',
  'cancelled'
);
CREATE TYPE "public"."hotel_payment_method" AS ENUM('cash', 'card', 'upi');
CREATE TYPE "public"."hotel_housekeeping_status" AS ENUM('pending', 'in_progress', 'completed', 'inspection');

CREATE TABLE "hotel_properties" (
  "id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
  "organization_id" uuid NOT NULL,
  "external_id" varchar(64) NOT NULL,
  "name" varchar(160) NOT NULL,
  "city" varchar(80),
  "address" text,
  "food_service_enabled" boolean DEFAULT false NOT NULL,
  "created_at" timestamptz DEFAULT now() NOT NULL,
  "updated_at" timestamptz DEFAULT now() NOT NULL
);

CREATE TABLE "hotel_room_categories" (
  "id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
  "property_id" uuid NOT NULL,
  "external_id" varchar(64) NOT NULL,
  "name" varchar(80) NOT NULL,
  "description" text DEFAULT '' NOT NULL,
  "base_price" numeric(12, 2) NOT NULL,
  "max_guests" integer DEFAULT 2 NOT NULL,
  "created_at" timestamptz DEFAULT now() NOT NULL,
  "updated_at" timestamptz DEFAULT now() NOT NULL
);

CREATE TABLE "hotel_rooms" (
  "id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
  "property_id" uuid NOT NULL,
  "category_id" uuid NOT NULL,
  "external_id" varchar(64) NOT NULL,
  "number" varchar(16) NOT NULL,
  "floor" integer NOT NULL,
  "status" "hotel_room_status" DEFAULT 'available' NOT NULL,
  "facilities" jsonb DEFAULT '[]'::jsonb NOT NULL,
  "base_price" numeric(12, 2) NOT NULL,
  "assigned_staff_id" varchar(64),
  "urgent_cleaning" boolean DEFAULT false NOT NULL,
  "notes" text,
  "created_at" timestamptz DEFAULT now() NOT NULL,
  "updated_at" timestamptz DEFAULT now() NOT NULL
);

CREATE TABLE "hotel_guests" (
  "id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
  "property_id" uuid NOT NULL,
  "external_id" varchar(64) NOT NULL,
  "full_name" varchar(160) NOT NULL,
  "email" varchar(320) DEFAULT '' NOT NULL,
  "phone" varchar(32) DEFAULT '' NOT NULL,
  "id_proof_type" varchar(40) DEFAULT '' NOT NULL,
  "id_proof_number" varchar(64) DEFAULT '' NOT NULL,
  "address" text DEFAULT '' NOT NULL,
  "id_proof_document_name" varchar(255),
  "id_proof_document_data_url" text,
  "id_proof_document_mime_type" varchar(128),
  "created_at" date NOT NULL
);

CREATE TABLE "hotel_bookings" (
  "id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
  "property_id" uuid NOT NULL,
  "external_id" varchar(64) NOT NULL,
  "guest_id" uuid NOT NULL,
  "room_id" uuid NOT NULL,
  "check_in" date NOT NULL,
  "check_out" date NOT NULL,
  "guests_count" integer NOT NULL,
  "status" "hotel_booking_status" DEFAULT 'confirmed' NOT NULL,
  "advance_paid" numeric(12, 2) DEFAULT '0' NOT NULL,
  "total_amount" numeric(12, 2) NOT NULL,
  "special_requests" text,
  "purpose_of_visit" varchar(160),
  "created_at" date NOT NULL
);

CREATE TABLE "hotel_payments" (
  "id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
  "property_id" uuid NOT NULL,
  "external_id" varchar(64) NOT NULL,
  "booking_id" uuid NOT NULL,
  "amount" numeric(12, 2) NOT NULL,
  "method" "hotel_payment_method" NOT NULL,
  "paid_at" date NOT NULL,
  "note" text,
  "created_at" timestamptz DEFAULT now() NOT NULL
);

CREATE TABLE "hotel_housekeeping_tasks" (
  "id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
  "property_id" uuid NOT NULL,
  "external_id" varchar(64) NOT NULL,
  "room_id" uuid NOT NULL,
  "status" "hotel_housekeeping_status" DEFAULT 'pending' NOT NULL,
  "assigned_to" varchar(64) NOT NULL,
  "started_at" timestamptz,
  "completed_at" timestamptz,
  "maintenance_note" text,
  "checklist_skipped" jsonb,
  "urgent" boolean DEFAULT false NOT NULL,
  "created_at" timestamptz DEFAULT now() NOT NULL,
  "updated_at" timestamptz DEFAULT now() NOT NULL
);

CREATE TABLE "hotel_notifications" (
  "id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
  "property_id" uuid NOT NULL,
  "external_id" varchar(64) NOT NULL,
  "title" varchar(200) NOT NULL,
  "body" text NOT NULL,
  "read" boolean DEFAULT false NOT NULL,
  "created_at" timestamptz DEFAULT now() NOT NULL
);

ALTER TABLE "hotel_properties" ADD CONSTRAINT "hotel_properties_organization_id_organizations_id_fk"
  FOREIGN KEY ("organization_id") REFERENCES "public"."organizations"("id") ON DELETE cascade ON UPDATE no action;
ALTER TABLE "hotel_room_categories" ADD CONSTRAINT "hotel_room_categories_property_id_hotel_properties_id_fk"
  FOREIGN KEY ("property_id") REFERENCES "public"."hotel_properties"("id") ON DELETE cascade ON UPDATE no action;
ALTER TABLE "hotel_rooms" ADD CONSTRAINT "hotel_rooms_property_id_hotel_properties_id_fk"
  FOREIGN KEY ("property_id") REFERENCES "public"."hotel_properties"("id") ON DELETE cascade ON UPDATE no action;
ALTER TABLE "hotel_rooms" ADD CONSTRAINT "hotel_rooms_category_id_hotel_room_categories_id_fk"
  FOREIGN KEY ("category_id") REFERENCES "public"."hotel_room_categories"("id") ON DELETE restrict ON UPDATE no action;
ALTER TABLE "hotel_guests" ADD CONSTRAINT "hotel_guests_property_id_hotel_properties_id_fk"
  FOREIGN KEY ("property_id") REFERENCES "public"."hotel_properties"("id") ON DELETE cascade ON UPDATE no action;
ALTER TABLE "hotel_bookings" ADD CONSTRAINT "hotel_bookings_property_id_hotel_properties_id_fk"
  FOREIGN KEY ("property_id") REFERENCES "public"."hotel_properties"("id") ON DELETE cascade ON UPDATE no action;
ALTER TABLE "hotel_bookings" ADD CONSTRAINT "hotel_bookings_guest_id_hotel_guests_id_fk"
  FOREIGN KEY ("guest_id") REFERENCES "public"."hotel_guests"("id") ON DELETE restrict ON UPDATE no action;
ALTER TABLE "hotel_bookings" ADD CONSTRAINT "hotel_bookings_room_id_hotel_rooms_id_fk"
  FOREIGN KEY ("room_id") REFERENCES "public"."hotel_rooms"("id") ON DELETE restrict ON UPDATE no action;
ALTER TABLE "hotel_payments" ADD CONSTRAINT "hotel_payments_property_id_hotel_properties_id_fk"
  FOREIGN KEY ("property_id") REFERENCES "public"."hotel_properties"("id") ON DELETE cascade ON UPDATE no action;
ALTER TABLE "hotel_payments" ADD CONSTRAINT "hotel_payments_booking_id_hotel_bookings_id_fk"
  FOREIGN KEY ("booking_id") REFERENCES "public"."hotel_bookings"("id") ON DELETE cascade ON UPDATE no action;
ALTER TABLE "hotel_housekeeping_tasks" ADD CONSTRAINT "hotel_hk_tasks_property_id_hotel_properties_id_fk"
  FOREIGN KEY ("property_id") REFERENCES "public"."hotel_properties"("id") ON DELETE cascade ON UPDATE no action;
ALTER TABLE "hotel_housekeeping_tasks" ADD CONSTRAINT "hotel_hk_tasks_room_id_hotel_rooms_id_fk"
  FOREIGN KEY ("room_id") REFERENCES "public"."hotel_rooms"("id") ON DELETE cascade ON UPDATE no action;
ALTER TABLE "hotel_notifications" ADD CONSTRAINT "hotel_notifications_property_id_hotel_properties_id_fk"
  FOREIGN KEY ("property_id") REFERENCES "public"."hotel_properties"("id") ON DELETE cascade ON UPDATE no action;

CREATE UNIQUE INDEX "hotel_properties_org_external_uidx" ON "hotel_properties" USING btree ("organization_id", "external_id");
CREATE UNIQUE INDEX "hotel_room_categories_prop_external_uidx" ON "hotel_room_categories" USING btree ("property_id", "external_id");
CREATE UNIQUE INDEX "hotel_rooms_prop_external_uidx" ON "hotel_rooms" USING btree ("property_id", "external_id");
CREATE UNIQUE INDEX "hotel_rooms_prop_number_uidx" ON "hotel_rooms" USING btree ("property_id", "number");
CREATE UNIQUE INDEX "hotel_guests_prop_external_uidx" ON "hotel_guests" USING btree ("property_id", "external_id");
CREATE UNIQUE INDEX "hotel_bookings_prop_external_uidx" ON "hotel_bookings" USING btree ("property_id", "external_id");
CREATE UNIQUE INDEX "hotel_payments_prop_external_uidx" ON "hotel_payments" USING btree ("property_id", "external_id");
CREATE UNIQUE INDEX "hotel_hk_tasks_prop_external_uidx" ON "hotel_housekeeping_tasks" USING btree ("property_id", "external_id");
CREATE UNIQUE INDEX "hotel_notifications_prop_external_uidx" ON "hotel_notifications" USING btree ("property_id", "external_id");