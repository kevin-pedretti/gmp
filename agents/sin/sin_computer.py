import math

def compute_sin(values: list[float]) -> list[float]:
    return [math.sin(v) for v in values]

if __name__ == "__main__":
    raw = input("Enter values in radians (space-separated): ")
    inputs = [float(x) for x in raw.split()]
    results = compute_sin(inputs)
    for v, r in zip(inputs, results):
        print(f"sin({v}) = {r:.6f}")
