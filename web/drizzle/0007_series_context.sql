ALTER TABLE "games" ADD COLUMN "series_game_number" integer;--> statement-breakpoint
ALTER TABLE "games" ADD COLUMN "if_necessary" boolean DEFAULT false NOT NULL;