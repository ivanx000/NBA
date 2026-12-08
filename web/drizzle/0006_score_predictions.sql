CREATE TABLE "score_predictions" (
	"game_id" text NOT NULL,
	"model_version" text NOT NULL,
	"generated_at" timestamp with time zone NOT NULL,
	"margin" real NOT NULL,
	"total" real NOT NULL,
	"home_pts" real NOT NULL,
	"away_pts" real NOT NULL,
	"margin_lo" real,
	"margin_hi" real,
	"total_lo" real,
	"total_hi" real,
	"elo_margin" real,
	"level_total" real,
	"features_hash" text,
	"is_pregame" boolean DEFAULT true NOT NULL,
	"source" text DEFAULT 'live' NOT NULL,
	CONSTRAINT "score_predictions_game_id_model_version_pk" PRIMARY KEY("game_id","model_version"),
	CONSTRAINT "score_predictions_source_check" CHECK ("score_predictions"."source" in ('live', 'backfill'))
);
--> statement-breakpoint
ALTER TABLE "score_predictions" ADD CONSTRAINT "score_predictions_game_id_games_game_id_fk" FOREIGN KEY ("game_id") REFERENCES "public"."games"("game_id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "score_predictions" ADD CONSTRAINT "score_predictions_model_version_model_versions_model_version_fk" FOREIGN KEY ("model_version") REFERENCES "public"."model_versions"("model_version") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
CREATE VIEW "public"."current_score_predictions" AS (select distinct on (game_id) * from score_predictions where is_pregame order by game_id, (source = 'live') desc, generated_at desc);