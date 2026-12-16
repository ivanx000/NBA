CREATE TABLE "live_player_lines" (
	"game_id" text PRIMARY KEY NOT NULL,
	"model_version" text NOT NULL,
	"updated_at" timestamp with time zone NOT NULL,
	"period" integer NOT NULL,
	"clock" real NOT NULL,
	"is_final" boolean DEFAULT false NOT NULL,
	"players" jsonb NOT NULL
);
--> statement-breakpoint
ALTER TABLE "live_player_lines" ADD CONSTRAINT "live_player_lines_game_id_games_game_id_fk" FOREIGN KEY ("game_id") REFERENCES "public"."games"("game_id") ON DELETE no action ON UPDATE no action;--> statement-breakpoint
ALTER TABLE "live_player_lines" ADD CONSTRAINT "live_player_lines_model_version_model_versions_model_version_fk" FOREIGN KEY ("model_version") REFERENCES "public"."model_versions"("model_version") ON DELETE no action ON UPDATE no action;