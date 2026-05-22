import math

def compute_cos(values: list[float]) -> list[float]:
    return [math.cos(v) for v in values]

if __name__ == "__main__":
    raw = input("Enter values in radians (space-separated): ")
    inputs = [float(x) for x in raw.split()]
    results = compute_cos(inputs)
    for v, r in zip(inputs, results):
        print(f"cos({v}) = {r:.6f}")
