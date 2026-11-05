import pandas as pd
import numpy as np
import json
import re

UP = "/root/.claude/uploads/1ec2f79b-5485-50e3-90a3-cc272bca9de3/"
files = {
    "2024-25": UP + "88fd9124-FantraxDraftResultsKappaBetaPhi2425.csv",
    "2025-26": UP + "8fb8a2f6-FantraxDraftResultsKappaBetaPhi2526.csv",
    "2026-27": UP + "96dd10c2-FantraxDraftResultsKappaBetaPhi2627.csv",
}

dfs = []
for season, path in files.items():
    df = pd.read_csv(path)
    df.columns = [c.strip() for c in df.columns]
    df["Season"] = season
    dfs.append(df)

all_df = pd.concat(dfs, ignore_index=True)
all_df = all_df.dropna(subset=["Player"])
all_df["Bid"] = pd.to_numeric(all_df["Bid"], errors="coerce")
all_df["Pick"] = pd.to_numeric(all_df["Pick"], errors="coerce")

# normalize player id (strip asterisks)
all_df["PlayerID"] = all_df["Player ID"].astype(str).str.replace("*", "", regex=False)

print("Rows per season:")
print(all_df.groupby("Season").size())
print()
print("Teams per season:")
for s in files:
    teams = sorted(all_df[all_df.Season==s]["Fantasy Team"].unique())
    print(s, len(teams), teams)
print()
print("Total budget spent per team per season:")
budget = all_df.groupby(["Season","Fantasy Team"])["Bid"].sum().reset_index()
print(budget.pivot(index="Fantasy Team", columns="Season", values="Bid"))

all_df.to_csv("/home/claude/fantrax/combined.csv", index=False)
print("\nSaved combined.csv, shape:", all_df.shape)
