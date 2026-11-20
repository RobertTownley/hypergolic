import { describe, it, expect } from "vitest";
import { isWithinWorkingHours } from "./workingHours";

const WEEKDAYS = [0, 1, 2, 3, 4];
const EVERY_DAY = [0, 1, 2, 3, 4, 5, 6];

function at(day: number, hours: number, minutes = 0): Date {
  return new Date(2025, 0, 6 + day, hours, minutes);
}

describe("isWithinWorkingHours", () => {
  it("treats unset config as always within", () => {
    expect(isWithinWorkingHours(null, at(0, 3))).toBe(true);
  });

  it("includes start and excludes end", () => {
    const config = { windows: [{ start: "12:00:00", end: "17:00:00", days: EVERY_DAY }], message: "" };
    expect(isWithinWorkingHours(config, at(0, 12))).toBe(true);
    expect(isWithinWorkingHours(config, at(0, 16, 59))).toBe(true);
    expect(isWithinWorkingHours(config, at(0, 17))).toBe(false);
    expect(isWithinWorkingHours(config, at(0, 11, 59))).toBe(false);
  });

  it("restricts windows to their days", () => {
    const config = { windows: [{ start: "12:00:00", end: "17:00:00", days: WEEKDAYS }], message: "" };
    expect(isWithinWorkingHours(config, at(4, 13))).toBe(true);
    expect(isWithinWorkingHours(config, at(5, 13))).toBe(false);
    expect(isWithinWorkingHours(config, at(6, 13))).toBe(false);
  });

  it("matches any of several windows", () => {
    const config = {
      windows: [
        { start: "09:00:00", end: "11:00:00", days: EVERY_DAY },
        { start: "13:00:00", end: "17:00:00", days: EVERY_DAY },
      ],
      message: "",
    };
    expect(isWithinWorkingHours(config, at(0, 10))).toBe(true);
    expect(isWithinWorkingHours(config, at(0, 12))).toBe(false);
    expect(isWithinWorkingHours(config, at(0, 14))).toBe(true);
  });

  it("attributes the post-midnight part of an overnight window to its start day", () => {
    const config = { windows: [{ start: "22:00:00", end: "02:00:00", days: [4] }], message: "" };
    expect(isWithinWorkingHours(config, at(4, 23))).toBe(true);
    expect(isWithinWorkingHours(config, at(5, 1))).toBe(true);
    expect(isWithinWorkingHours(config, at(5, 23))).toBe(false);
    expect(isWithinWorkingHours(config, at(4, 1))).toBe(false);
  });
});
