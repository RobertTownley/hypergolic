import type { BuildingBlock } from "@/types/api";
import { getJson } from "@/api/http";

export async function fetchCatalog(): Promise<BuildingBlock[]> {
  return getJson("/api/harness/catalog", "Failed to load building blocks");
}
