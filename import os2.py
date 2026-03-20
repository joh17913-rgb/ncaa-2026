import os
import re
import numpy as np
import pandas as pd

from sklearn.linear_model import LogisticRegression
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.metrics import brier_score_loss, log_loss

try:
    import lightgbm as lgb
    HAS_LGB = True
except Exception:
    HAS_LGB = False

DATA_DIR = "."
TARGET_SEASON = 2026
TRAIN_START_M = 2003
TRAIN_START_W = 2010  # women's detailed results begin later


# ============================================================
# Utilities
# ============================================================

def parse_seed(seed):
    if pd.isna(seed):
        return np.nan
    m = re.search(r"(\d+)", str(seed))
    return int(m.group(1)) if m else np.nan


def sigmoid(x):
    return 1.0 / (1.0 + np.exp(-x))


def shrink_probabilities(p, k=0.92):
    p = np.asarray(p, dtype=float)
    return 0.5 + k * (p - 0.5)


def apply_upset_adjustment(df: pd.DataFrame, pred: np.ndarray, base_k: float, model_type: str):
    """
    Calibrate predictions toward 0.5 for Brier score stability.
    Then apply stronger shrinkage for large seed gaps where overconfidence is common.

    Logic:
    1) global shrink toward 0.5
    2) extra seed-gap-aware shrink
    3) optional slight underdog bump for strong upset profiles
    """
    pred = shrink_probabilities(pred, k=base_k)

    if "diff_SeedNum" in df.columns:
        seed_gap = df["diff_SeedNum"].abs().fillna(0)
        gap_k = np.where(seed_gap <= 3, 0.95, np.where(seed_gap <= 6, 0.90, 0.85))
        pred = 0.5 + gap_k * (pred - 0.5)

    # Optional small underdog bump when the underdog profile looks dangerous.
    # Team1 is the underdog when its seed number is larger.
    if "diff_SeedNum" in df.columns:
        team1_underdog = df["diff_SeedNum"].fillna(0) > 0
        bump_mask = np.zeros(len(df), dtype=bool)

        if "diff_recent_margin" in df.columns:
            bump_mask |= (team1_underdog & (df["diff_recent_margin"].fillna(0) > 1.5))
        if "diff_orpct" in df.columns:
            bump_mask |= (team1_underdog & (df["diff_orpct"].fillna(0) > 0.02))
        if "diff_topct" in df.columns:
            bump_mask |= (team1_underdog & (df["diff_topct"].fillna(0) < -0.015))
        if "diff_ftr" in df.columns:
            bump_mask |= (team1_underdog & (df["diff_ftr"].fillna(0) > 0.03))

        bump = np.where(bump_mask, 0.015, 0.0)
        pred = np.where(team1_underdog, pred + bump, pred)
        pred = np.where(~team1_underdog, pred - bump, pred)

    pred = np.clip(pred, 1e-6, 1 - 1e-6)
    return pred


def season_train_start(prefix: str) -> int:
    return TRAIN_START_M if prefix == "M" else TRAIN_START_W


# ============================================================
# Loaders
# ============================================================

def load_csv(name: str) -> pd.DataFrame:
    path = os.path.join(DATA_DIR, name)
    return pd.read_csv(path)


def get_prefix_data(prefix: str):
    reg = load_csv(f"{prefix}RegularSeasonDetailedResults.csv")
    tour = load_csv(f"{prefix}NCAATourneyCompactResults.csv")
    seeds = load_csv(f"{prefix}NCAATourneySeeds.csv")
    teams = load_csv(f"{prefix}Teams.csv")
    team_conf = load_csv(f"{prefix}TeamConferences.csv")
    conf_tourney = load_csv(f"{prefix}ConferenceTourneyGames.csv")
    massey = None
    if prefix == "M":
        massey = load_csv("MMasseyOrdinals.csv")
    return reg, tour, seeds, teams, team_conf, conf_tourney, massey


# ============================================================
# Long game format + team stats
# ============================================================

def detailed_to_long(reg: pd.DataFrame) -> pd.DataFrame:
    w = pd.DataFrame({
        "Season": reg["Season"],
        "DayNum": reg["DayNum"],
        "TeamID": reg["WTeamID"],
        "OppTeamID": reg["LTeamID"],
        "Score": reg["WScore"],
        "OppScore": reg["LScore"],
        "Loc": reg["WLoc"],
        "NumOT": reg["NumOT"],
        "Win": 1,
        "FGM": reg["WFGM"], "FGA": reg["WFGA"],
        "FGM3": reg["WFGM3"], "FGA3": reg["WFGA3"],
        "FTM": reg["WFTM"], "FTA": reg["WFTA"],
        "OR": reg["WOR"], "DR": reg["WDR"],
        "Ast": reg["WAst"], "TO": reg["WTO"],
        "Stl": reg["WStl"], "Blk": reg["WBlk"], "PF": reg["WPF"],
        "OppFGM": reg["LFGM"], "OppFGA": reg["LFGA"],
        "OppFGM3": reg["LFGM3"], "OppFGA3": reg["LFGA3"],
        "OppFTM": reg["LFTM"], "OppFTA": reg["LFTA"],
        "OppOR": reg["LOR"], "OppDR": reg["LDR"],
        "OppAst": reg["LAst"], "OppTO": reg["LTO"],
        "OppStl": reg["LStl"], "OppBlk": reg["LBlk"], "OppPF": reg["LPF"],
    })

    l = pd.DataFrame({
        "Season": reg["Season"],
        "DayNum": reg["DayNum"],
        "TeamID": reg["LTeamID"],
        "OppTeamID": reg["WTeamID"],
        "Score": reg["LScore"],
        "OppScore": reg["WScore"],
        "Loc": reg["WLoc"].map({"H": "A", "A": "H", "N": "N"}),
        "NumOT": reg["NumOT"],
        "Win": 0,
        "FGM": reg["LFGM"], "FGA": reg["LFGA"],
        "FGM3": reg["LFGM3"], "FGA3": reg["LFGA3"],
        "FTM": reg["LFTM"], "FTA": reg["LFTA"],
        "OR": reg["LOR"], "DR": reg["LDR"],
        "Ast": reg["LAst"], "TO": reg["LTO"],
        "Stl": reg["LStl"], "Blk": reg["LBlk"], "PF": reg["LPF"],
        "OppFGM": reg["WFGM"], "OppFGA": reg["WFGA"],
        "OppFGM3": reg["WFGM3"], "OppFGA3": reg["WFGA3"],
        "OppFTM": reg["WFTM"], "OppFTA": reg["WFTA"],
        "OppOR": reg["WOR"], "OppDR": reg["WDR"],
        "OppAst": reg["WAst"], "OppTO": reg["WTO"],
        "OppStl": reg["WStl"], "OppBlk": reg["WBlk"], "OppPF": reg["WPF"],
    })

    out = pd.concat([w, l], ignore_index=True)
    out["Margin"] = out["Score"] - out["OppScore"]
    out["IsHome"] = (out["Loc"] == "H").astype(int)
    out["IsAway"] = (out["Loc"] == "A").astype(int)
    out["IsNeutral"] = (out["Loc"] == "N").astype(int)

    out["FGPct"] = out["FGM"] / out["FGA"].replace(0, np.nan)
    out["FG3Pct"] = out["FGM3"] / out["FGA3"].replace(0, np.nan)
    out["FTPct"] = out["FTM"] / out["FTA"].replace(0, np.nan)
    out["eFGPct"] = (out["FGM"] + 0.5 * out["FGM3"]) / out["FGA"].replace(0, np.nan)

    out["Poss"] = out["FGA"] - out["OR"] + out["TO"] + 0.475 * out["FTA"]
    out["OppPoss"] = out["OppFGA"] - out["OppOR"] + out["OppTO"] + 0.475 * out["OppFTA"]
    out["ORtg"] = 100.0 * out["Score"] / out["Poss"].replace(0, np.nan)
    out["DRtg"] = 100.0 * out["OppScore"] / out["OppPoss"].replace(0, np.nan)
    out["NetRtg"] = out["ORtg"] - out["DRtg"]

    out["TOPct"] = out["TO"] / out["Poss"].replace(0, np.nan)
    out["OppTOPct"] = out["OppTO"] / out["OppPoss"].replace(0, np.nan)
    out["ORPct"] = out["OR"] / (out["OR"] + out["OppDR"]).replace(0, np.nan)
    out["DRPct"] = out["DR"] / (out["DR"] + out["OppOR"]).replace(0, np.nan)
    out["FTR"] = out["FTA"] / out["FGA"].replace(0, np.nan)

    return out


# ============================================================
# SRS
# ============================================================

def fit_srs_for_season(reg: pd.DataFrame, season: int, ridge: float = 1.0, home_adv: bool = True):
    g = reg.loc[reg["Season"] == season, ["WTeamID", "LTeamID", "WScore", "LScore", "WLoc"]].copy()
    team_ids = np.sort(pd.unique(pd.concat([g["WTeamID"], g["LTeamID"]], ignore_index=True)))
    team_to_idx = {t: i for i, t in enumerate(team_ids)}

    n = len(g)
    p = len(team_ids) + (1 if home_adv else 0)
    X = np.zeros((n, p), dtype=float)
    y = (g["WScore"] - g["LScore"]).astype(float).to_numpy()

    for r, row in enumerate(g.itertuples(index=False)):
        X[r, team_to_idx[row.WTeamID]] = 1.0
        X[r, team_to_idx[row.LTeamID]] = -1.0
        if home_adv:
            if row.WLoc == "H":
                X[r, -1] = 1.0
            elif row.WLoc == "A":
                X[r, -1] = -1.0
            else:
                X[r, -1] = 0.0

    # sum-to-zero identification for team ratings
    # augment with a soft constraint and ridge penalty
    A = X.T @ X
    b = X.T @ y
    A += ridge * np.eye(p)

    if len(team_ids) > 0:
        c = np.zeros((p,))
        c[:len(team_ids)] = 1.0
        A += 1000.0 * np.outer(c, c)

    beta = np.linalg.solve(A, b)

    srs = pd.DataFrame({
        "Season": season,
        "TeamID": team_ids,
        "SRS": beta[:len(team_ids)]
    })
    home = beta[-1] if home_adv else 0.0
    return srs, home


def build_srs_features(reg: pd.DataFrame, seasons):
    out = []
    home_rows = []
    for season in seasons:
        srs, h = fit_srs_for_season(reg, season)
        out.append(srs)
        home_rows.append({"Season": season, "HomeAdv": h})
    return pd.concat(out, ignore_index=True), pd.DataFrame(home_rows)


# ============================================================
# Team season features
# ============================================================

def build_recent_form(long_df: pd.DataFrame, last_n: int = 10) -> pd.DataFrame:
    long_df = long_df.sort_values(["Season", "TeamID", "DayNum"]).copy()
    long_df["RecentWinPctN"] = (
        long_df.groupby(["Season", "TeamID"])["Win"]
        .transform(lambda s: s.shift(0).rolling(last_n, min_periods=1).mean())
    )
    long_df["RecentMarginN"] = (
        long_df.groupby(["Season", "TeamID"])["Margin"]
        .transform(lambda s: s.shift(0).rolling(last_n, min_periods=1).mean())
    )
    out = long_df.groupby(["Season", "TeamID"]).agg(
        recent_win_pct=("RecentWinPctN", "last"),
        recent_margin=("RecentMarginN", "last"),
    ).reset_index()
    return out


def build_team_features(prefix: str):
    reg, tour, seeds, teams, team_conf, conf_tourney, massey = get_prefix_data(prefix)
    long_df = detailed_to_long(reg)

    team = long_df.groupby(["Season", "TeamID"]).agg(
        games=("Win", "size"),
        wins=("Win", "sum"),
        win_pct=("Win", "mean"),
        avg_margin=("Margin", "mean"),
        avg_score=("Score", "mean"),
        avg_opp_score=("OppScore", "mean"),
        avg_num_ot=("NumOT", "mean"),
        home_win_pct=("Win", lambda s: s.iloc[np.where(long_df.loc[s.index, "Loc"].eq("H"))[0]].mean() if (long_df.loc[s.index, "Loc"] == "H").any() else np.nan),
        away_win_pct=("Win", lambda s: s.iloc[np.where(long_df.loc[s.index, "Loc"].eq("A"))[0]].mean() if (long_df.loc[s.index, "Loc"] == "A").any() else np.nan),
        neutral_win_pct=("Win", lambda s: s.iloc[np.where(long_df.loc[s.index, "Loc"].eq("N"))[0]].mean() if (long_df.loc[s.index, "Loc"] == "N").any() else np.nan),
        fg_pct=("FGPct", "mean"),
        fg3_pct=("FG3Pct", "mean"),
        ft_pct=("FTPct", "mean"),
        efg_pct=("eFGPct", "mean"),
        ortg=("ORtg", "mean"),
        drtg=("DRtg", "mean"),
        netrtg=("NetRtg", "mean"),
        topct=("TOPct", "mean"),
        orpct=("ORPct", "mean"),
        drpct=("DRPct", "mean"),
        ftr=("FTR", "mean"),
        avg_ast=("Ast", "mean"),
        avg_to=("TO", "mean"),
        avg_or=("OR", "mean"),
        avg_dr=("DR", "mean"),
        avg_stl=("Stl", "mean"),
        avg_blk=("Blk", "mean"),
        avg_pf=("PF", "mean"),
    ).reset_index()

    recent = build_recent_form(long_df, last_n=10)
    team = team.merge(recent, on=["Season", "TeamID"], how="left")

    seasons = sorted(team["Season"].unique())
    srs, home_adv = build_srs_features(reg, seasons)
    team = team.merge(srs, on=["Season", "TeamID"], how="left")

    seeds = seeds.copy()
    seeds["SeedNum"] = seeds["Seed"].apply(parse_seed)
    team = team.merge(seeds[["Season", "TeamID", "SeedNum"]], on=["Season", "TeamID"], how="left")

    conf_tourney_wins = pd.concat([
        conf_tourney[["Season", "WTeamID"]].rename(columns={"WTeamID": "TeamID"}).assign(conf_tourney_wins=1),
        conf_tourney[["Season", "LTeamID"]].rename(columns={"LTeamID": "TeamID"}).assign(conf_tourney_wins=0),
    ], ignore_index=True).groupby(["Season", "TeamID"], as_index=False)["conf_tourney_wins"].sum()
    team = team.merge(conf_tourney_wins, on=["Season", "TeamID"], how="left")

    team = team.merge(team_conf[["Season", "TeamID", "ConfAbbrev"]], on=["Season", "TeamID"], how="left")
    team = team.merge(teams[["TeamID", "TeamName"]], on="TeamID", how="left")

    if prefix == "M" and massey is not None:
        m = massey.copy()
        # latest rating per system/team before tournament selection window
        m = m.sort_values(["Season", "TeamID", "SystemName", "RankingDayNum"])
        m = m.groupby(["Season", "TeamID", "SystemName"], as_index=False).tail(1)
        msum = m.groupby(["Season", "TeamID"]).agg(
            massey_mean=("OrdinalRank", "mean"),
            massey_median=("OrdinalRank", "median"),
            massey_min=("OrdinalRank", "min"),
            massey_max=("OrdinalRank", "max"),
            massey_count=("OrdinalRank", "size"),
        ).reset_index()
        team = team.merge(msum, on=["Season", "TeamID"], how="left")

    team["prefix"] = prefix
    return team, tour


# ============================================================
# Matchup dataset
# ============================================================

def build_matchup_rows(games: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for row in games.itertuples(index=False):
        t1, t2 = sorted([row.WTeamID, row.LTeamID])
        y = 1 if row.WTeamID == t1 else 0
        rows.append((row.Season, t1, t2, y))
        rows.append((row.Season, t2, t1, 1 - y))  # symmetric duplication
    return pd.DataFrame(rows, columns=["Season", "Team1", "Team2", "y"])


def merge_team_features(matchups: pd.DataFrame, team_feats: pd.DataFrame) -> pd.DataFrame:
    t1 = team_feats.add_prefix("T1_").rename(columns={"T1_Season": "Season", "T1_TeamID": "Team1"})
    t2 = team_feats.add_prefix("T2_").rename(columns={"T2_Season": "Season", "T2_TeamID": "Team2"})
    df = matchups.merge(t1, on=["Season", "Team1"], how="left")
    df = df.merge(t2, on=["Season", "Team2"], how="left")

    diff_candidates = [
        "games", "wins", "win_pct", "avg_margin", "avg_score", "avg_opp_score", "avg_num_ot",
        "home_win_pct", "away_win_pct", "neutral_win_pct", "fg_pct", "fg3_pct", "ft_pct", "efg_pct",
        "ortg", "drtg", "netrtg", "topct", "orpct", "drpct", "ftr", "avg_ast", "avg_to",
        "avg_or", "avg_dr", "avg_stl", "avg_blk", "avg_pf", "recent_win_pct", "recent_margin",
        "SRS", "SeedNum", "conf_tourney_wins", "massey_mean", "massey_median", "massey_min",
        "massey_max", "massey_count"
    ]
    for c in diff_candidates:
        c1 = f"T1_{c}"
        c2 = f"T2_{c}"
        if c1 in df.columns and c2 in df.columns:
            df[f"diff_{c}"] = df[c1] - df[c2]

    if "T1_ConfAbbrev" in df.columns and "T2_ConfAbbrev" in df.columns:
        df["same_conf"] = (df["T1_ConfAbbrev"] == df["T2_ConfAbbrev"]).astype(int)

    # helpful nonlinearities
    if "diff_SeedNum" in df.columns:
        df["abs_seed_diff"] = df["diff_SeedNum"].abs()
    if "diff_SRS" in df.columns:
        df["abs_srs_diff"] = df["diff_SRS"].abs()
    if "diff_massey_mean" in df.columns:
        df["abs_massey_diff"] = df["diff_massey_mean"].abs()

    return df


# ============================================================
# Validation helpers
# ============================================================

def fit_logistic(train_df: pd.DataFrame, feature_cols):
    pipe = Pipeline([
        ("imputer", SimpleImputer(strategy="median")),
        ("model", LogisticRegression(max_iter=4000, C=1.0))
    ])
    pipe.fit(train_df[feature_cols], train_df["y"])
    return pipe


def fit_lightgbm(train_df: pd.DataFrame, feature_cols):
    if not HAS_LGB:
        return None
    model = lgb.LGBMClassifier(
        n_estimators=400,
        learning_rate=0.03,
        num_leaves=31,
        min_child_samples=30,
        subsample=0.8,
        colsample_bytree=0.8,
        reg_alpha=0.5,
        reg_lambda=1.0,
        objective="binary",
        random_state=42,
    )
    X = train_df[feature_cols].copy()
    X = X.fillna(X.median(numeric_only=True))
    model.fit(X, train_df["y"])
    return model


def evaluate_by_season(df: pd.DataFrame, feature_cols, min_valid_season=None, model_type="logistic", apply_calibration=True):
    seasons = sorted(df["Season"].unique())
    rows = []
    oof = []

    for season in seasons:
        if min_valid_season is not None and season < min_valid_season:
            continue
        tr = df[df["Season"] < season].copy()
        va = df[df["Season"] == season].copy()
        if tr.empty or va.empty:
            continue

        if model_type == "logistic":
            model = fit_logistic(tr, feature_cols)
            pred = model.predict_proba(va[feature_cols])[:, 1]
            base_k = 0.92
        else:
            model = fit_lightgbm(tr, feature_cols)
            if model is None:
                raise RuntimeError("LightGBM is not installed in this environment.")
            Xv = va[feature_cols].copy().fillna(tr[feature_cols].median(numeric_only=True))
            pred = model.predict_proba(Xv)[:, 1]
            base_k = 0.89

        if apply_calibration:
            pred = apply_upset_adjustment(va, pred, base_k=base_k, model_type=model_type)
        else:
            pred = np.clip(pred, 1e-6, 1 - 1e-6)

        brier = brier_score_loss(va["y"], pred)
        ll = log_loss(va["y"], pred)
        rows.append({"Season": season, "Brier": brier, "LogLoss": ll, "n": len(va)})
        tmp = va[["Season", "Team1", "Team2", "y"]].copy()
        tmp["pred"] = pred
        oof.append(tmp)

    score_df = pd.DataFrame(rows)
    oof_df = pd.concat(oof, ignore_index=True) if oof else pd.DataFrame()
    return score_df, oof_df


# ============================================================
# Submission
# ============================================================

def parse_submission_ids(sub: pd.DataFrame):
    parts = sub["ID"].str.split("_", expand=True)
    out = sub.copy()
    out["Season"] = parts[0].astype(int)
    out["Team1"] = parts[1].astype(int)
    out["Team2"] = parts[2].astype(int)
    return out


def predict_submission_rows(sub_rows: pd.DataFrame, team_feats: pd.DataFrame, model, feature_cols, model_type="logistic"):
    test = merge_team_features(sub_rows[["Season", "Team1", "Team2"]].copy(), team_feats)
    X = test[feature_cols].copy()

    if model_type == "logistic":
        pred = model.predict_proba(X)[:, 1]
        pred = apply_upset_adjustment(test, pred, base_k=0.92, model_type=model_type)
    else:
        X = X.fillna(X.median(numeric_only=True))
        pred = model.predict_proba(X)[:, 1]
        pred = apply_upset_adjustment(test, pred, base_k=0.89, model_type=model_type)

    out = sub_rows[["ID"]].copy()
    out["Pred"] = np.clip(pred, 1e-6, 1 - 1e-6)
    return out


# ============================================================
# End-to-end runner
# ============================================================

def build_training_frame(prefix: str):
    team_feats, tour = build_team_features(prefix)
    train_start = season_train_start(prefix)
    tour = tour[tour["Season"] >= train_start].copy()
    matchups = build_matchup_rows(tour)
    train_df = merge_team_features(matchups, team_feats)
    return team_feats, train_df


def choose_features(df: pd.DataFrame, mode="seed_srs_plus"):
    base = [c for c in ["diff_SeedNum", "diff_SRS"] if c in df.columns]
    plus = [
        "diff_recent_win_pct", "diff_recent_margin", "diff_efg_pct", "diff_ortg",
        "diff_drtg", "diff_netrtg", "diff_topct", "diff_orpct", "diff_ftr",
        "diff_win_pct", "diff_avg_margin", "same_conf", "diff_conf_tourney_wins"
    ]
    men_extra = ["diff_massey_mean", "diff_massey_median", "diff_massey_min", "diff_massey_max"]

    if mode == "seed_srs":
        feats = base
    elif mode == "seed_srs_plus":
        feats = base + [c for c in plus if c in df.columns]
    else:
        feats = base + [c for c in plus if c in df.columns] + [c for c in men_extra if c in df.columns]
    return feats


def main():
    print("Building men training frame...")
    men_team, men_train = build_training_frame("M")
    print("Building women training frame...")
    women_team, women_train = build_training_frame("W")

    men_feats = choose_features(men_train, mode="full")
    women_feats = choose_features(women_train, mode="seed_srs_plus")

    print("=== MEN logistic validation (with upset calibration) ===")
    men_scores_log, _ = evaluate_by_season(men_train, men_feats, min_valid_season=2016, model_type="logistic", apply_calibration=True)
    print(men_scores_log)
    print("MEN mean Brier:", men_scores_log["Brier"].mean())

    print("=== WOMEN logistic validation (with upset calibration) ===")
    women_scores_log, _ = evaluate_by_season(women_train, women_feats, min_valid_season=2016, model_type="logistic", apply_calibration=True)
    print(women_scores_log)
    print("WOMEN mean Brier:", women_scores_log["Brier"].mean())

    if HAS_LGB:
        print("=== MEN LightGBM validation (with upset calibration) ===")
        men_scores_lgb, _ = evaluate_by_season(men_train, men_feats, min_valid_season=2016, model_type="lightgbm", apply_calibration=True)
        print(men_scores_lgb)
        print("MEN mean Brier (LGB):", men_scores_lgb["Brier"].mean())

        print("=== WOMEN LightGBM validation (with upset calibration) ===")
        women_scores_lgb, _ = evaluate_by_season(women_train, women_feats, min_valid_season=2016, model_type="lightgbm", apply_calibration=True)
        print(women_scores_lgb)
        print("WOMEN mean Brier (LGB):", women_scores_lgb["Brier"].mean())

    # Fit final logistic models on all historical seasons before target season
    men_final = men_train[men_train["Season"] < TARGET_SEASON].copy()
    women_final = women_train[women_train["Season"] < TARGET_SEASON].copy()

    men_model = fit_logistic(men_final, men_feats)
    women_model = fit_logistic(women_final, women_feats)

    sub = load_csv("SampleSubmissionStage2.csv")
    subp = parse_submission_ids(sub)

    men_sub_rows = subp[subp["Team1"] < 3000].copy()
    women_sub_rows = subp[subp["Team1"] >= 3000].copy()

    men_pred = predict_submission_rows(men_sub_rows, men_team, men_model, men_feats, model_type="logistic")
    women_pred = predict_submission_rows(women_sub_rows, women_team, women_model, women_feats, model_type="logistic")

    final_sub = pd.concat([men_pred, women_pred], ignore_index=True).sort_values("ID")
    final_sub.to_csv("submission_seed_srs_logistic_calibrated.csv", index=False)
    print("Saved submission_seed_srs_logistic_calibrated.csv")

    # Optional LightGBM final submissions
    if HAS_LGB:
        men_model_lgb = fit_lightgbm(men_final, men_feats)
        women_model_lgb = fit_lightgbm(women_final, women_feats)
        men_pred_lgb = predict_submission_rows(men_sub_rows, men_team, men_model_lgb, men_feats, model_type="lightgbm")
        women_pred_lgb = predict_submission_rows(women_sub_rows, women_team, women_model_lgb, women_feats, model_type="lightgbm")
        final_sub_lgb = pd.concat([men_pred_lgb, women_pred_lgb], ignore_index=True).sort_values("ID")
        final_sub_lgb.to_csv("submission_seed_srs_lightgbm_calibrated.csv", index=False)
        print("Saved submission_seed_srs_lightgbm_calibrated.csv")


if __name__ == "__main__":
    main()
