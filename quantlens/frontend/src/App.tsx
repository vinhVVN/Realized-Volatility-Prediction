import { useEffect } from 'react';
import { useMarketStore } from './store';
import { useMarketSocket } from './hooks/useMarketSocket';
import { FeatureInspector } from './components/FeatureInspector';
import { OrderBookDepth } from './components/OrderBookDepth';
import { ForecastChart } from './components/ForecastChart';
import { RiskGauge } from './components/RiskGauge';
import { XAIPanel } from './components/XAIPanel';
import { TradingConsole } from './components/TradingConsole';
import type { MarketDataPayload } from './lib/types';
import './index.css';

function App() {
  const isConnected = useMarketStore(state => state.isConnected);
  const setMarketData = useMarketStore(state => state.setMarketData);

  // Use the WebSocket hook to stream data
  useMarketSocket('ws://localhost:8000/ws/market');

  // Fetch initial snapshot on mount
  useEffect(() => {
    fetch('http://localhost:8000/api/snapshot')
      .then(res => res.json())
      .then((data: MarketDataPayload) => {
        setMarketData(data);
      })
      .catch(err => console.error("Failed to fetch initial snapshot:", err));
  }, [setMarketData]);

  return (
    <div className="dashboard-container">
      <header>
        <h1>QuantLens Terminal</h1>
        <div className="status-indicator">
          <span>Backend Stream</span>
          <div className={`status-dot ${isConnected ? 'connected' : ''}`} />
        </div>
      </header>

      <aside>
        <FeatureInspector />
        <RiskGauge />
      </aside>

      <main>
        <OrderBookDepth />
        <ForecastChart />
      </main>
      
      <section style={{ gridColumn: '1 / -1' }} className="flex flex-col gap-6">
        <TradingConsole />
        <XAIPanel />
      </section>
    </div>
  );
}

export default App;
