import os
from strategies.universal import UniversalStrategy

# Strategy Registry (single engine, user-facing names hidden)
STRATEGIES = {
    "Universal Strategy": UniversalStrategy,
    "Universal": UniversalStrategy
}


def list_strategies():
    strategies_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "strategies")
    strategies = []
    if not os.path.exists(strategies_path):
        os.makedirs(strategies_path)
    for f in os.listdir(strategies_path):
        if f.endswith(".py") and f != "__init__.py":
            strategies.append(f[:-3])
    return strategies


def load_strategy_class(strategy_name):
    # Always fall back to Universal engine; user-facing “strategy” = config
    return STRATEGIES.get(strategy_name, UniversalStrategy)
