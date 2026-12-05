CREATE TYPE "public"."product_slug" AS ENUM('admin', 'hotel', 'pg-monitor', 'school-monitor', 'hospital-monitor');
CREATE TYPE "public"."role_name" AS ENUM('super_admin', 'org_admin', 'operator', 'viewer');

CREATE TABLE "organizations" (
  "id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
  "name" varchar(120) NOT NULL,
  "primary_product" "product_slug" NOT NULL,
  "created_at" timestamptz DEFAULT now() NOT NULL,
  "updated_at" timestamptz DEFAULT now() NOT NULL
);

CREATE TABLE "users" (
  "id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
  "organization_id" uuid NOT NULL,
  "email" varchar(320) NOT NULL,
  "password_hash" text NOT NULL,
  "role" "role_name" DEFAULT 'operator' NOT NULL,
  "locked_until" timestamptz,
  "failed_login_count" integer DEFAULT 0 NOT NULL,
  "created_at" timestamptz DEFAULT now() NOT NULL,
  "updated_at" timestamptz DEFAULT now() NOT NULL
);

CREATE TABLE "refresh_sessions" (
  "id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
  "user_id" uuid NOT NULL,
  "product" "product_slug" NOT NULL,
  "token_hash" text NOT NULL,
  "expires_at" timestamptz NOT NULL,
  "revoked_at" timestamptz,
  "replaced_by_session_id" uuid,
  "user_agent" varchar(512),
  "ip_address" varchar(64),
  "created_at" timestamptz DEFAULT now() NOT NULL
);

CREATE TABLE "audit_logs" (
  "id" uuid PRIMARY KEY DEFAULT gen_random_uuid() NOT NULL,
  "actor_user_id" uuid,
  "action" varchar(120) NOT NULL,
  "resource" varchar(120) NOT NULL,
  "ip_address" varchar(64),
  "user_agent" varchar(512),
  "metadata" jsonb DEFAULT '{}'::jsonb,
  "created_at" timestamptz DEFAULT now() NOT NULL
);

ALTER TABLE "users" ADD CONSTRAINT "users_organization_id_organizations_id_fk" FOREIGN KEY ("organization_id") REFERENCES "public"."organizations"("id") ON DELETE cascade ON UPDATE no action;
ALTER TABLE "refresh_sessions" ADD CONSTRAINT "refresh_sessions_user_id_users_id_fk" FOREIGN KEY ("user_id") REFERENCES "public"."users"("id") ON DELETE cascade ON UPDATE no action;

CREATE UNIQUE INDEX "users_org_email_uidx" ON "users" USING btree ("organization_id","email");
CREATE INDEX "refresh_sessions_token_hash_idx" ON "refresh_sessions" USING btree ("token_hash");
CREATE INDEX "audit_logs_created_at_idx" ON "audit_logs" USING btree ("created_at");