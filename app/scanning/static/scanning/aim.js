export function aimBounds(width, height) {
    const side = Math.min(width, height) * 2 / 3;
    return {
        left: (width - side) / 2,
        right: (width + side) / 2,
        top: (height - side) / 2,
        bottom: (height + side) / 2,
    };
}

export function scaleBounds(bounds, scaleX, scaleY) {
    return {
        left: bounds.left * scaleX,
        right: bounds.right * scaleX,
        top: bounds.top * scaleY,
        bottom: bounds.bottom * scaleY,
    };
}

function containsPoint(bounds, { x, y }) {
    return x >= bounds.left && x <= bounds.right && y >= bounds.top && y <= bounds.bottom;
}

function edges(corners) {
    return corners.map((from, index) => {
        const to = corners[(index + 1) % corners.length];
        return { from, dx: to.x - from.x, dy: to.y - from.y };
    });
}

function containsAim(corners, bounds) {
    const x = (bounds.left + bounds.right) / 2;
    const y = (bounds.top + bounds.bottom) / 2;
    const sides = edges(corners).map(({ from, dx, dy }) => dx * (y - from.y) - dy * (x - from.x));
    return sides.every(side => side > 0) || sides.every(side => side < 0);
}

function intersectsFrame(corners, bounds) {
    const frame = [
        { x: bounds.left, y: bounds.top },
        { x: bounds.right, y: bounds.top },
        { x: bounds.right, y: bounds.bottom },
        { x: bounds.left, y: bounds.bottom },
    ];
    // Two convex polygons are disjoint only if an edge normal separates their projections.
    const normals = [{ dx: 1, dy: 0 }, { dx: 0, dy: 1 }, ...edges(corners)];
    return normals.every(({ dx, dy }) => {
        const project = point => -dy * point.x + dx * point.y;
        const code = corners.map(project);
        const square = frame.map(project);
        return Math.max(...code) >= Math.min(...square) && Math.max(...square) >= Math.min(...code);
    });
}

export function selectAimedCode(codes, bounds) {
    const visible = codes.filter(({ corners }) => intersectsFrame(corners, bounds));
    if (visible.length > 1) return { ambiguous: true };

    const [code] = visible;
    if (code && code.corners.every(point => containsPoint(bounds, point)) &&
        containsAim(code.corners, bounds)) {
        return { text: code.text };
    }
    return {};
}
