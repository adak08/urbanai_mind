function centerOf(ring) {
  const [x, y] = ring.reduce(([x, y], [a, b]) => [x + a, y + b], [0, 0]);
  return [x / ring.length, y / ring.length];
}

export function previewCells(grid) {
  if (!Array.isArray(grid?.features)) return [];
  const cells = grid.features.flatMap(({ geometry, properties }) => {
    if (geometry?.type === "Polygon") return [{ id: properties.h3_id, rings: geometry.coordinates }];
    if (geometry?.type === "MultiPolygon") return [{ id: properties.h3_id, rings: geometry.coordinates.flat() }];
    return [];
  });
  const positions = cells.flatMap(({ rings }) => rings.flat());
  if (!positions.length) return [];
  // Project against the local latitude so the preview keeps the boundary's aspect ratio.
  const lonScale = Math.cos(30.73 * Math.PI / 180);
  const xs = positions.map(([x]) => x * lonScale);
  const ys = positions.map(([, y]) => y);
  const width = Math.max(...xs) - Math.min(...xs);
  const height = Math.max(...ys) - Math.min(...ys);
  const mx = Math.min(...xs) + width / 2;
  const my = Math.min(...ys) + height / 2;
  const scale = Math.min(342 / width, 244 / height);
  const project = ([lon, lat]) => [190 + (lon * lonScale - mx) * scale, 135 - (lat - my) * scale].map((n) => Number(n.toFixed(2)));
  return cells.map(({ id, rings }) => {
    const points = rings.map((ring) => ring.map(project));
    return { id, shape: points.map((ring) => `M${ring.map((point) => point.join(",")).join("L")}Z`).join(" "), center: centerOf(points[0]) };
  });
}
