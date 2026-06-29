import { create } from 'zustand';
import type { MarketDataPayload, FeatureSnapshot, BookSnapshot, AIBlock } from './lib/types';

interface MarketState {
    features: FeatureSnapshot | null;
    book: BookSnapshot | null;
    ai: AIBlock | null;
    isConnected: boolean;
    lastUpdateMs: number;
    setMarketData: (data: MarketDataPayload) => void;
    setConnectionStatus: (status: boolean) => void;
}

export const useMarketStore = create<MarketState>((set) => ({
    features: null,
    book: null,
    ai: null,
    isConnected: false,
    lastUpdateMs: 0,
    setMarketData: (data) => set((state) => ({
        features: data.features !== undefined ? data.features : state.features,
        book: data.book !== undefined ? data.book : state.book,
        ai: data.ai !== undefined ? data.ai : state.ai,
        lastUpdateMs: Date.now(),
    })),
    setConnectionStatus: (status) => set({ isConnected: status }),
}));
