"""
Analyze GitHub activities of students in the Ifi-Softwareentwicklung-SoSe2026
organisation.

Goals
-----
* Collect commit activity per student, per exercise assignment.
* Detect usage patterns (time-of-day, day-of-week, commit frequency).
* Identify potential barriers (students who never committed beyond the initial
  bot commit, very-late submissions, single-commit submissions, etc.).
* Export results as CSV files and PNG plots to the ``reports/`` directory.

Usage
-----
1.  Copy ``.env.example`` to ``.env`` and set your ``GITHUB_TOKEN``.
2.  ``pip install -r requirements.txt``
3.  ``python analyze.py``

The script uses the public GitHub REST API via PyGithub.  A fine-grained
personal-access token with **Contents: read** and **Metadata: read** scopes
for the target organisation is sufficient.  Without a token only 60 requests/h
are allowed, which is usually not enough.
"""

from __future__ import annotations

import logging
import os
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns
from dotenv import load_dotenv
from github import Github, GithubException

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

ORG_NAME = "Ifi-Softwareentwicklung-SoSe2026"

# Prefix used by GitHub Classroom when creating per-student repositories.
CLASSROOM_PREFIX = "ifi-softwareentwicklung-sose2026-classroom-"

# Logins that should not count as student activity.
BOT_LOGINS: set[str] = {
    "github-classroom[bot]",
    "web-flow",
}

# Output directory for reports and plots.
REPORTS_DIR = Path("reports")

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Repository helpers
# ---------------------------------------------------------------------------


def is_task_description_repo(repo_name: str) -> bool:
    """Return True if the repo contains the task description (not a student repo).

    Task-description repos follow the pattern ``exercise_NN`` or
    ``exercise_NN.N`` (no classroom prefix).
    """
    lower = repo_name.lower()
    return lower.startswith("exercise_") and not lower.startswith(CLASSROOM_PREFIX)


def is_classroom_template(repo_name: str, forks_count: int) -> bool:
    """Heuristic: a classroom repo with many forks is the template, not a
    student submission.

    GitHub Classroom names templates like
    ``<prefix>exercise_00-exercise_00`` and then each student's copy gets a
    suffix ``-N``.  Templates typically have forks_count > 1.
    """
    if not repo_name.startswith(CLASSROOM_PREFIX):
        return False
    suffix = repo_name[len(CLASSROOM_PREFIX):]
    # A template has the assignment name repeated: e.g. "exercise_00-exercise_00"
    parts = suffix.split("-")
    # If the last part is purely numeric it is a student repo, not a template.
    if parts and parts[-1].isdigit():
        return False
    return True


def extract_exercise_name(repo_name: str) -> str:
    """Extract a normalised exercise name from a classroom repository name.

    Should only be called with repo names that start with ``CLASSROOM_PREFIX``.

    Example
    -------
    ``ifi-softwareentwicklung-sose2026-classroom-exercise_03-exercise_03-2``
    → ``exercise_03``
    """
    if not repo_name.startswith(CLASSROOM_PREFIX):
        return repo_name
    suffix = repo_name[len(CLASSROOM_PREFIX):]
    # suffix looks like: exercise_03-exercise_03-2
    # The exercise name is the part before the first "-exercise_"
    parts = suffix.split("-exercise_")
    if len(parts) >= 1:
        raw = parts[0]  # e.g. "exercise_03"
        # Strip any leading "exercise_" duplication
        return raw if raw.startswith("exercise_") else f"exercise_{raw}"
    return suffix


def get_student_repos(org) -> list:
    """Return all student (per-student-submission) repositories in the org."""
    student_repos = []
    for repo in org.get_repos():
        name = repo.name
        if not name.startswith(CLASSROOM_PREFIX):
            continue
        if is_classroom_template(name, repo.forks_count):
            log.info("  Skipping template repo: %s", name)
            continue
        student_repos.append(repo)
    log.info("Found %d student repos", len(student_repos))
    return student_repos


def get_task_repos(org) -> list:
    """Return task-description repositories."""
    task_repos = []
    for repo in org.get_repos():
        if is_task_description_repo(repo.name):
            task_repos.append(repo)
    log.info("Found %d task-description repos", len(task_repos))
    return task_repos


# ---------------------------------------------------------------------------
# Commit collection
# ---------------------------------------------------------------------------


def fetch_commits(repo, exclude_bots: bool = True) -> list[dict]:
    """Return a list of commit dicts for *repo*, excluding bot commits."""
    commits = []
    try:
        for commit in repo.get_commits():
            author_login = (
                commit.author.login if commit.author else None
            )
            if exclude_bots and author_login in BOT_LOGINS:
                continue
            committer_name = commit.commit.author.name or ""
            if exclude_bots and committer_name.endswith("[bot]"):
                continue
            ts = commit.commit.author.date  # datetime (UTC)
            commits.append(
                {
                    "sha": commit.sha,
                    "author_login": author_login,
                    "author_name": committer_name,
                    "timestamp": ts,
                    "message": commit.commit.message.split("\n")[0][:120],
                }
            )
    except GithubException as exc:
        log.warning("Could not fetch commits for %s: %s", repo.name, exc)
    return commits


# ---------------------------------------------------------------------------
# Activity analysis
# ---------------------------------------------------------------------------


def build_activity_dataframe(student_repos: list) -> pd.DataFrame:
    """Collect commits from all student repos and return a flat DataFrame."""
    rows: list[dict] = []

    for repo in student_repos:
        exercise = extract_exercise_name(repo.name)
        log.info("Fetching commits: %s  (exercise=%s)", repo.name, exercise)
        commits = fetch_commits(repo)

        if not commits:
            # Record an empty row so we can count non-submitters.
            rows.append(
                {
                    "repo": repo.name,
                    "exercise": exercise,
                    "author_login": None,
                    "author_name": None,
                    "timestamp": None,
                    "hour": None,
                    "weekday": None,
                    "weekday_name": None,
                    "message": None,
                    "sha": None,
                }
            )
        else:
            for c in commits:
                ts: datetime | None = c["timestamp"]
                rows.append(
                    {
                        "repo": repo.name,
                        "exercise": exercise,
                        "author_login": c["author_login"],
                        "author_name": c["author_name"],
                        "timestamp": ts,
                        "hour": ts.hour if ts else None,
                        "weekday": ts.weekday() if ts else None,  # 0=Mon
                        "weekday_name": ts.strftime("%A") if ts else None,
                        "message": c["message"],
                        "sha": c["sha"],
                    }
                )

    df = pd.DataFrame(rows)
    if not df.empty and "timestamp" in df.columns:
        df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    return df


# ---------------------------------------------------------------------------
# Barrier / pattern detection
# ---------------------------------------------------------------------------


def compute_per_repo_stats(df: pd.DataFrame) -> pd.DataFrame:
    """Compute per-repository activity statistics."""
    if df.empty:
        return pd.DataFrame()

    # Repos with at least one human commit
    active = df.dropna(subset=["sha"])

    stats_rows = []
    for repo_name, grp in df.groupby("repo"):
        human_commits = grp.dropna(subset=["sha"])
        n_commits = len(human_commits)
        first_commit = human_commits["timestamp"].min() if n_commits else None
        last_commit = human_commits["timestamp"].max() if n_commits else None
        stats_rows.append(
            {
                "repo": repo_name,
                "exercise": grp["exercise"].iloc[0],
                "n_commits": n_commits,
                "first_commit": first_commit,
                "last_commit": last_commit,
                "submitted": n_commits > 0,
            }
        )

    stats = pd.DataFrame(stats_rows)
    return stats


def detect_barriers(stats: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Identify common barriers from per-repo stats.

    Returns a dict of labelled barrier DataFrames.
    """
    barriers: dict[str, pd.DataFrame] = {}

    if stats.empty:
        return barriers

    # 1. No submission (never committed)
    not_submitted = stats[~stats["submitted"]]
    if not not_submitted.empty:
        barriers["no_submission"] = not_submitted[["repo", "exercise"]]

    # 2. Single-commit submission (possible copy-paste without iterative work)
    single_commit = stats[stats["submitted"] & (stats["n_commits"] == 1)]
    if not single_commit.empty:
        barriers["single_commit"] = single_commit[["repo", "exercise", "n_commits"]]

    return barriers


# ---------------------------------------------------------------------------
# Visualisation
# ---------------------------------------------------------------------------


def _ensure_reports_dir() -> None:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)


def plot_submission_rate(stats: pd.DataFrame) -> None:
    """Bar chart: submission rate per exercise."""
    if stats.empty:
        return
    _ensure_reports_dir()

    rate = (
        stats.groupby("exercise")["submitted"]
        .agg(["sum", "count"])
        .rename(columns={"sum": "submitted", "count": "total"})
        .reset_index()
    )
    rate["not_submitted"] = rate["total"] - rate["submitted"]
    rate = rate.sort_values("exercise")

    fig, ax = plt.subplots(figsize=(10, 5))
    x = range(len(rate))
    ax.bar(x, rate["submitted"], label="Submitted", color="steelblue")
    ax.bar(
        x,
        rate["not_submitted"],
        bottom=rate["submitted"],
        label="Not submitted",
        color="lightcoral",
    )
    ax.set_xticks(list(x))
    ax.set_xticklabels(rate["exercise"], rotation=30, ha="right")
    ax.set_ylabel("Number of student repos")
    ax.set_title("Submission rate per exercise")
    ax.legend()
    plt.tight_layout()
    out = REPORTS_DIR / "submission_rate.png"
    plt.savefig(out, dpi=150)
    plt.close()
    log.info("Saved %s", out)


def plot_commits_per_exercise(stats: pd.DataFrame) -> None:
    """Box plot: commit count distribution per exercise."""
    if stats.empty:
        return
    submitted = stats[stats["submitted"]]
    if submitted.empty:
        return
    _ensure_reports_dir()

    fig, ax = plt.subplots(figsize=(10, 5))
    exercises = sorted(submitted["exercise"].unique())
    grouped = submitted.groupby("exercise")["n_commits"].apply(list)
    data = [grouped.get(ex, []) for ex in exercises]
    ax.boxplot(data, labels=exercises, patch_artist=True)
    ax.set_ylabel("Number of commits")
    ax.set_title("Commit count distribution per exercise (submitted repos only)")
    plt.xticks(rotation=30, ha="right")
    plt.tight_layout()
    out = REPORTS_DIR / "commits_per_exercise.png"
    plt.savefig(out, dpi=150)
    plt.close()
    log.info("Saved %s", out)


def plot_hour_distribution(df: pd.DataFrame) -> None:
    """Histogram: commits by hour of day."""
    active = df.dropna(subset=["hour"])
    if active.empty:
        return
    _ensure_reports_dir()

    fig, ax = plt.subplots(figsize=(10, 5))
    ax.hist(active["hour"], bins=24, range=(0, 24), color="steelblue", edgecolor="white")
    ax.set_xlabel("Hour of day (UTC)")
    ax.set_ylabel("Number of commits")
    ax.set_title("Commit activity by hour of day")
    ax.set_xticks(range(0, 25, 2))
    plt.tight_layout()
    out = REPORTS_DIR / "hour_distribution.png"
    plt.savefig(out, dpi=150)
    plt.close()
    log.info("Saved %s", out)


def plot_weekday_distribution(df: pd.DataFrame) -> None:
    """Bar chart: commits by weekday."""
    active = df.dropna(subset=["weekday"])
    if active.empty:
        return
    _ensure_reports_dir()

    weekday_order = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    counts = active["weekday_name"].value_counts().reindex(weekday_order, fill_value=0)

    fig, ax = plt.subplots(figsize=(10, 5))
    counts.plot(kind="bar", ax=ax, color="steelblue", edgecolor="white")
    ax.set_xlabel("Day of week")
    ax.set_ylabel("Number of commits")
    ax.set_title("Commit activity by day of week")
    plt.xticks(rotation=30, ha="right")
    plt.tight_layout()
    out = REPORTS_DIR / "weekday_distribution.png"
    plt.savefig(out, dpi=150)
    plt.close()
    log.info("Saved %s", out)


def plot_commit_timeline(df: pd.DataFrame) -> None:
    """Scatter plot: commits over time, coloured by exercise."""
    active = df.dropna(subset=["timestamp"])
    if active.empty:
        return
    _ensure_reports_dir()

    fig, ax = plt.subplots(figsize=(14, 6))
    exercises = sorted(active["exercise"].unique())
    palette = sns.color_palette("tab10", len(exercises))
    for ex, color in zip(exercises, palette):
        subset = active[active["exercise"] == ex]
        ax.scatter(subset["timestamp"], [ex] * len(subset), color=color, alpha=0.6, label=ex)
    ax.set_xlabel("Date (UTC)")
    ax.set_title("Commit timeline by exercise")
    ax.legend(title="Exercise", bbox_to_anchor=(1.01, 1), loc="upper left")
    plt.tight_layout()
    out = REPORTS_DIR / "commit_timeline.png"
    plt.savefig(out, dpi=150)
    plt.close()
    log.info("Saved %s", out)


# ---------------------------------------------------------------------------
# Report export
# ---------------------------------------------------------------------------


def export_reports(df: pd.DataFrame, stats: pd.DataFrame, barriers: dict) -> None:
    """Write CSV files to the reports directory."""
    _ensure_reports_dir()

    if not df.empty:
        out = REPORTS_DIR / "all_commits.csv"
        df.to_csv(out, index=False)
        log.info("Saved %s", out)

    if not stats.empty:
        out = REPORTS_DIR / "repo_stats.csv"
        stats.to_csv(out, index=False)
        log.info("Saved %s", out)

    for label, barrier_df in barriers.items():
        out = REPORTS_DIR / f"barrier_{label}.csv"
        barrier_df.to_csv(out, index=False)
        log.info("Saved %s  (%d entries)", out, len(barrier_df))


# ---------------------------------------------------------------------------
# Summary printing
# ---------------------------------------------------------------------------


def print_summary(stats: pd.DataFrame, barriers: dict) -> None:
    """Print a human-readable summary to stdout."""
    if stats.empty:
        print("No data collected.")
        return

    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)
    total = len(stats)
    submitted = stats["submitted"].sum()
    print(f"Total student repos : {total}")
    print(f"Submitted           : {submitted} ({100 * submitted / total:.1f}%)")
    print(f"Not submitted       : {total - submitted}")

    print("\nPer-exercise breakdown:")
    for ex, grp in stats.groupby("exercise"):
        n = len(grp)
        s = grp["submitted"].sum()
        med = grp.loc[grp["submitted"], "n_commits"].median()
        med_str = f"{med:.0f}" if not pd.isna(med) else "–"
        print(f"  {ex:<20} total={n:3d}  submitted={s:3d}  median commits={med_str}")

    if barriers:
        print("\nDetected barriers:")
        for label, bdf in barriers.items():
            print(f"  {label}: {len(bdf)} repos")

    print("=" * 60 + "\n")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main() -> None:
    load_dotenv()
    token = os.getenv("GITHUB_TOKEN") or None

    if not token:
        log.warning(
            "GITHUB_TOKEN not set.  Unauthenticated requests are rate-limited "
            "(60 req/h) and may not see private repos."
        )

    g = Github(token)

    try:
        org = g.get_organization(ORG_NAME)
        log.info("Connected to organisation: %s", org.login)
    except GithubException as exc:
        log.error("Cannot access organisation %s: %s", ORG_NAME, exc)
        sys.exit(1)

    log.info("Discovering repositories …")
    task_repos = get_task_repos(org)
    student_repos = get_student_repos(org)

    log.info("Task-description repos: %s", [r.name for r in task_repos])

    log.info("Collecting commit data …")
    df = build_activity_dataframe(student_repos)

    log.info("Computing per-repo statistics …")
    stats = compute_per_repo_stats(df)

    log.info("Detecting barriers …")
    barriers = detect_barriers(stats)

    log.info("Generating plots …")
    plot_submission_rate(stats)
    plot_commits_per_exercise(stats)
    plot_hour_distribution(df)
    plot_weekday_distribution(df)
    plot_commit_timeline(df)

    log.info("Exporting CSVs …")
    export_reports(df, stats, barriers)

    print_summary(stats, barriers)
    log.info("Done.  Results written to: %s/", REPORTS_DIR)


if __name__ == "__main__":
    main()
