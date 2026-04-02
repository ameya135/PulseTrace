import { create } from "zustand";

interface AppState {
  selectedSessionId: string | null;
  selectedTraceId: string | null;
  setSelectedSessionId: (id: string | null) => void;
  setSelectedTraceId: (id: string | null) => void;
}

export const useAppStore = create<AppState>((set) => ({
  selectedSessionId: null,
  selectedTraceId: null,
  setSelectedSessionId: (id) => set({ selectedSessionId: id, selectedTraceId: null }),
  setSelectedTraceId: (id) => set({ selectedTraceId: id }),
}));
