import { createAsyncThunk, createSlice, type PayloadAction } from "@reduxjs/toolkit";
import type { BlockKind, BlockRef, BuildingBlock } from "@/types/api";
import { fetchCatalog } from "@/api/catalog";
import { dedupeCondition } from "@/store/dedupeThunk";
import type { RootState } from "@/store";

export type HarnessView = "catalog" | "source";
export type SourceFilter = "all" | "mine" | "builtin";

export interface CatalogState {
  view: HarnessView;
  blocks: BuildingBlock[];
  loaded: boolean;
  loading: boolean;
  error: string | null;
  selected: BlockRef | null;
  query: string;
  /** Empty means every kind. */
  kinds: BlockKind[];
  source: SourceFilter;
}

const initialState: CatalogState = {
  view: "catalog",
  blocks: [],
  loaded: false,
  loading: false,
  error: null,
  selected: null,
  query: "",
  kinds: [],
  source: "all",
};

export const loadCatalog = createAsyncThunk(
  "catalog/load",
  // `force` bypasses the in-flight dedupe for an explicit refresh.
  async (_arg: { force?: boolean } | undefined) => fetchCatalog(),
  { condition: dedupeCondition<{ force?: boolean } | undefined>("catalog/load") },
);

const catalogSlice = createSlice({
  name: "catalog",
  initialState,
  reducers: {
    setHarnessView(state, action: PayloadAction<HarnessView>) {
      state.view = action.payload;
    },
    selectBlock(state, action: PayloadAction<BlockRef | null>) {
      state.selected = action.payload;
    },
    setCatalogQuery(state, action: PayloadAction<string>) {
      state.query = action.payload;
    },
    toggleCatalogKind(state, action: PayloadAction<BlockKind>) {
      const kind = action.payload;
      state.kinds = state.kinds.includes(kind)
        ? state.kinds.filter((k) => k !== kind)
        : [...state.kinds, kind];
    },
    clearCatalogKinds(state) {
      state.kinds = [];
    },
    setCatalogSource(state, action: PayloadAction<SourceFilter>) {
      state.source = action.payload;
    },
  },
  extraReducers: (builder) => {
    builder
      .addCase(loadCatalog.pending, (state) => {
        state.loading = true;
        state.error = null;
      })
      .addCase(loadCatalog.fulfilled, (state, action) => {
        state.loading = false;
        state.loaded = true;
        state.blocks = action.payload;
      })
      .addCase(loadCatalog.rejected, (state, action) => {
        state.loading = false;
        state.error = action.error.message ?? "Failed to load building blocks";
      });
  },
});

export const selectHarnessView = (s: RootState) => s.catalog.view;
export const selectCatalog = (s: RootState) => s.catalog;
export const selectSelectedBlock = (s: RootState): BuildingBlock | null => {
  const ref = s.catalog.selected;
  if (!ref) return null;
  return s.catalog.blocks.find((b) => b.kind === ref.kind && b.id === ref.id) ?? null;
};

export const {
  setHarnessView,
  selectBlock,
  setCatalogQuery,
  toggleCatalogKind,
  clearCatalogKinds,
  setCatalogSource,
} = catalogSlice.actions;
export default catalogSlice.reducer;
