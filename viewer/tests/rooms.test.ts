import { describe, expect, it } from "vitest";
import { floorAt, pointInPolygon, polygonArea, polygonCentroid, roomAt } from "../src/lib/rooms";
import type { FloorInfo, Point2, Room } from "../src/types";

const square: Point2[] = [[0, 0], [4, 0], [4, 4], [0, 4]];
const lShape: Point2[] = [[0, 0], [4, 0], [4, 1], [1, 1], [1, 4], [0, 4]];

describe("rooms", () => {
  it("point in polygon handles convex and concave rooms", () => {
    expect(pointInPolygon(2, 2, square)).toBe(true);
    expect(pointInPolygon(5, 2, square)).toBe(false);
    expect(pointInPolygon(0.5, 3, lShape)).toBe(true);
    expect(pointInPolygon(3, 3, lShape)).toBe(false); // the notch of the L
  });

  it("area and centroid", () => {
    expect(Math.abs(polygonArea(square))).toBeCloseTo(16);
    expect(polygonCentroid(square)).toEqual([2, 2]);
    const [cx, cz] = polygonCentroid(lShape);
    expect(cx).toBeLessThan(2);
    expect(cz).toBeLessThan(2);
  });

  it("roomAt prefers the smallest containing room on that floor", () => {
    const rooms: Room[] = [
      { id: "big", name: "Bedroom", floor: 1, polygon: square },
      { id: "closet", name: "Closet", floor: 1, polygon: [[3, 3], [4, 3], [4, 4], [3, 4]] },
      { id: "below", name: "Kitchen", floor: 0, polygon: square },
    ];
    expect(roomAt(rooms, 1, 3.5, 3.5)?.id).toBe("closet");
    expect(roomAt(rooms, 1, 1, 1)?.id).toBe("big");
    expect(roomAt(rooms, 0, 1, 1)?.id).toBe("below");
    expect(roomAt(rooms, 2, 1, 1)).toBeNull();
  });

  it("floorAt picks the floor you are standing on", () => {
    const floors: FloorInfo[] = [
      { id: 0, name: "G", elevation: 0, ceiling: 2.7, area: 90 },
      { id: 1, name: "1", elevation: 3, ceiling: 5.6, area: 90 },
    ];
    expect(floorAt(floors, 0)?.id).toBe(0);
    expect(floorAt(floors, 1.5)?.id).toBe(0); // halfway up the stairs
    expect(floorAt(floors, 2.6)?.id).toBe(1); // top steps count as upstairs
    expect(floorAt(floors, 3.0)?.id).toBe(1);
  });
});
