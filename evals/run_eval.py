"""评测入口。用法:
uv run python evals/run_eval.py --tag baseline [--judge] [--repeat 2] [--filter 案例id]
"""

from triage_agent.eval.runner import main

if __name__ == "__main__":
    main()
