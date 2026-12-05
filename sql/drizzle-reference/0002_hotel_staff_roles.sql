CREATE TABLE IF NOT EXISTS "hotel_staff_roles" (
  "id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
  "organization_id" uuid NOT NULL REFERENCES "organizations"("id") ON DELETE CASCADE,
  "external_id" varchar(64) NOT NULL,
  "label" varchar(120) NOT NULL,
  "description" text,
  "builtin" boolean DEFAULT false NOT NULL,
  "created_at" timestamp with time zone DEFAULT now() NOT NULL,
  "updated_at" timestamp with time zone DEFAULT now() NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS "hotel_staff_roles_org_external_uidx" ON "hotel_staff_roles" ("organization_id", "external_id");