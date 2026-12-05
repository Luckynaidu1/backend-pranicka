CREATE TABLE IF NOT EXISTS "hotel_employees" (
  "id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
  "organization_id" uuid NOT NULL REFERENCES "organizations"("id") ON DELETE CASCADE,
  "property_id" uuid NOT NULL REFERENCES "hotel_properties"("id") ON DELETE CASCADE,
  "staff_role_id" uuid NOT NULL REFERENCES "hotel_staff_roles"("id") ON DELETE RESTRICT,
  "external_id" varchar(64) NOT NULL,
  "first_name" varchar(80) NOT NULL,
  "last_name" varchar(80) NOT NULL,
  "full_name" varchar(160) NOT NULL,
  "phone" varchar(32) DEFAULT '' NOT NULL,
  "email" varchar(320) NOT NULL,
  "username" varchar(80) NOT NULL,
  "password_hash" text NOT NULL,
  "company" varchar(160),
  "permissions" jsonb DEFAULT '[]' NOT NULL,
  "status" varchar(16) DEFAULT 'active' NOT NULL,
  "created_at" timestamp with time zone DEFAULT now() NOT NULL,
  "updated_at" timestamp with time zone DEFAULT now() NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS "hotel_employees_org_external_uidx" ON "hotel_employees" ("organization_id", "external_id");
CREATE UNIQUE INDEX IF NOT EXISTS "hotel_employees_org_email_uidx" ON "hotel_employees" ("organization_id", "email");
CREATE UNIQUE INDEX IF NOT EXISTS "hotel_employees_org_username_uidx" ON "hotel_employees" ("organization_id", "username");