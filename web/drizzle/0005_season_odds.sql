CREATE TABLE "season_odds" (
	"season" text NOT NULL,
	"as_of" date NOT NULL,
	"team_id" integer NOT NULL,
	"wins_now" integer NOT NULL,
	"losses_now" integer NOT NULL,
	"wins_mean" real NOT NULL,
	"losses_mean" real NOT NULL,
	"wins_p10" real NOT NULL,
	"wins_p90" real NOT NULL,
	"seed_probs" real[] NOT NULL,
	"top6_prob" real NOT NULL,
	"playin_prob" real NOT NULL,
	"playoff_prob" real NOT NULL,
	"round2_prob" real NOT NULL,
	"conf_finals_prob" real NOT NULL,
	"finals_prob" real NOT NULL,
	"title_prob" real NOT NULL,
	"rating" real NOT NULL,
	"n_sims" integer NOT NULL,
	"method" text NOT NULL,
	"created_at" timestamp with time zone DEFAULT now() NOT NULL,
	CONSTRAINT "season_odds_season_as_of_team_id_pk" PRIMARY KEY("season","as_of","team_id"),
	CONSTRAINT "season_odds_title_check" CHECK ("season_odds"."title_prob" between 0 and 1)
);
--> statement-breakpoint
ALTER TABLE "season_odds" ADD CONSTRAINT "season_odds_team_id_teams_team_id_fk" FOREIGN KEY ("team_id") REFERENCES "public"."teams"("team_id") ON DELETE no action ON UPDATE no action;