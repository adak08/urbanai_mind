const fs = require("node:fs");
const h3 = require("h3-js");

const boundary = JSON.parse(fs.readFileSync(0, "utf8"));
if (boundary.type !== "Polygon") {
  throw new Error("The Chandigarh source must be a GeoJSON Polygon.");
}

const candidates = Object.fromEntries([8, 9].map((resolution) => {
  const ids = h3.polygonToCellsExperimental(
    boundary.coordinates,
    resolution,
    h3.POLYGON_TO_CELLS_FLAGS.containmentOverlappingBbox,
    true,
  );
  const cells = [...new Set(ids)].sort().map((id) => {
    if (!h3.isValidCell(id) || h3.getResolution(id) !== resolution) {
      throw new Error(`Unexpected H3 cell ${id} at resolution ${resolution}.`);
    }

    return {
      h3_id: id,
      full_geom: { type: "Polygon", coordinates: [h3.cellToBoundary(id, true)] },
    };
  });
  return [resolution, cells];
}));

process.stdout.write(JSON.stringify(candidates));
