export const aimFrameRatio = 2 / 3;

export function aimBounds(imageSide) {
    const inset = imageSide * (1 - aimFrameRatio) / 2;
    return {
        left: inset,
        right: imageSide - inset,
        top: inset,
        bottom: imageSide - inset,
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

export function selectAimedCode(codes, bounds) {
    const wholeCodes = codes.filter(({ corners }) => corners.every(point => containsPoint(bounds, point)));
    if (wholeCodes.length > 1) return { ambiguous: true };

    const [code] = wholeCodes;
    if (code && containsAim(code.corners, bounds)) {
        return { text: code.text };
    }
    return {};
}
