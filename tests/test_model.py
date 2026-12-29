import pytest

from requisight.reader import reader

RETRY = """def load(client, address):
    for attempt in range(5):
        try:
            return client.get(address).raise_for_status()
        except httpx.HTTPError:
            time.sleep(2 ** attempt)
"""
DISTANCE = """def distance(a, b):
    lat, lon = radians(b.lat - a.lat), radians(b.lon - a.lon)
    inner = sin(lat / 2) ** 2 + cos(a.lat) * cos(b.lat) * sin(lon / 2) ** 2
    return 2 * EARTH_RADIUS * asin(sqrt(inner))
"""
TRAINING = """for images, labels in loader:
    optimizer.zero_grad()
    loss = criterion(network(images), labels)
    loss.backward()
    optimizer.step()
"""


@pytest.mark.parametrize(
    ("question", "right"),
    [
        ("Retrying requests when an external service fails", 0),
        ("Calculating the distance between two points on a map", 1),
        ("Training neural networks", 2),
    ],
)
def test_trained_model_connects_a_requirement_with_code(question, right):
    near = reader().encode([RETRY, DISTANCE, TRAINING]) @ reader().ask(question)
    assert near.argmax() == right
