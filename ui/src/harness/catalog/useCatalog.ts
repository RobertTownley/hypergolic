import { useCallback, useEffect, useMemo } from "react";
import { useAppDispatch, useAppSelector } from "@/store";
import {
  loadCatalog,
  selectCatalog,
  selectBlock,
  setCatalogQuery,
  setCatalogSource,
  toggleCatalogKind,
  clearCatalogKinds,
  type SourceFilter,
} from "@/store/catalogSlice";
import type { BlockKind, BlockRef } from "@/types/api";
import { countByKind, filterBlocks } from "./blocks";

export function useCatalog() {
  const dispatch = useAppDispatch();
  const catalog = useAppSelector(selectCatalog);
  const { loaded, blocks, query, kinds, source } = catalog;

  useEffect(() => {
    if (!loaded) void dispatch(loadCatalog(undefined));
  }, [loaded, dispatch]);

  const groups = useMemo(() => filterBlocks(blocks, { query, kinds, source }), [blocks, query, kinds, source]);
  const counts = useMemo(() => countByKind(blocks), [blocks]);

  return {
    ...catalog,
    groups,
    counts,
    refresh: useCallback(() => void dispatch(loadCatalog({ force: true })), [dispatch]),
    select: useCallback((ref: BlockRef) => dispatch(selectBlock(ref)), [dispatch]),
    setQuery: useCallback((q: string) => dispatch(setCatalogQuery(q)), [dispatch]),
    toggleKind: useCallback((k: BlockKind) => dispatch(toggleCatalogKind(k)), [dispatch]),
    clearKinds: useCallback(() => dispatch(clearCatalogKinds()), [dispatch]),
    setSource: useCallback((s: SourceFilter) => dispatch(setCatalogSource(s)), [dispatch]),
  };
}
