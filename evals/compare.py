"""评测对比入口。用法:
uv run python evals/compare.py evals/reports/基线.json evals/reports/新版本.json
"""

from triage_agent.eval.compare import main

if __name__ == "__main__":
    main()
