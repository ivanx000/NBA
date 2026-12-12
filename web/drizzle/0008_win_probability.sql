CREATE TABLE "win_probability" (
	"game_id" text PRIMARY KEY NOT NULL,
	"model_version" text NOT NULL,
	"updated_at" timestamp with time zone NOT NULL,
	"period" integer NOT NULL,
	"clock" real NOT NULL,
	"home_score" integer NOT NULL,
	"away_score" integer NOT NULL,
	"home_win_prob" real NOT NULL,
	"pregame_prob" real NOT NULL,
	"is_final" boolean DEFAULT false NOT NULL,
	"points" jsonb NOT NULL,
	"source" text DEFAULT 'live' NOT NULL,
	CONSTRAINT "win_probability_source_check" CHECK ("win_probability"."source" in ('live', 'backfill'))
);
--> statement-breakpoint
ALTER TABLE "win_probability" ADD CONSTRAINT "win_probability_game_id_games_game_id_fk" FOREIGN KEY ("game_id") REFERENCES "public"."games"("game_id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "win_probability" ADD CONSTRAINT "win_probability_model_version_model_versions_model_version_fk" FOREIGN KEY ("model_version") REFERENCES "public"."model_versions"("model_version") ON DELETE no action ON UPDATE no action;