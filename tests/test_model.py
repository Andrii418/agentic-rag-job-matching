import pytest

from requisight.paths import MODEL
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


def test_network_gives_the_same_answer_on_every_processor():
    onnx = pytest.importorskip("onnx")
    graph = onnx.load(MODEL / "question.onnx").graph
    multiplied = {node.input[1] for node in graph.node if node.op_type == "MatMulInteger"}
    weights = [onnx.numpy_helper.to_array(item) for item in graph.initializer if item.name in multiplied]
    assert len(weights) == len(multiplied) > 0
    assert max(abs(weight.astype(int)).max() for weight in weights) <= 64
