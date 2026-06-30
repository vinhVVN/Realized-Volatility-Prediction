import { useEffect, useRef, useState } from 'react';
import { createChart, ColorType, LineSeries } from 'lightweight-charts';
import { useMarketStore } from '../../store';
import { formatPrice } from '../../lib/formatters';
import { motion, AnimatePresence } from 'framer-motion';

export const PnLSimulator = () => {
    const sim = useMarketStore(state => state.sim);
    const features = useMarketStore(state => state.features);
    const chartContainerRef = useRef<HTMLDivElement>(null);
    const baselineSeriesRef = useRef<any>(null);
    const aiSeriesRef = useRef<any>(null);

    const [isChartReady, setIsChartReady] = useState(false);

    useEffect(() => {
        if (!chartContainerRef.current) return;

        const chart = createChart(chartContainerRef.current, {
            layout: {
                background: { type: ColorType.Solid, color: 'transparent' },
                textColor: '#94a3b8',
            },
            grid: {
                vertLines: { color: 'rgba(255, 255, 255, 0.05)' },
                horzLines: { color: 'rgba(255, 255, 255, 0.05)' },
            },
            rightPriceScale: {
                borderVisible: false,
            },
            timeScale: {
                borderVisible: false,
                timeVisible: true,
                secondsVisible: false,
            },
            height: 250,
        });

        const baselineSeries = chart.addSeries(LineSeries, {
            color: 'rgba(148, 163, 184, 0.6)', // Muted gray for Baseline
            lineWidth: 2,
            title: 'Baseline Equity',
        });
        
        const aiSeries = chart.addSeries(LineSeries, {
            color: '#10b981', // Neon Emerald for AI
            lineWidth: 3,
            title: 'AI Bot Equity',
            // shadowColor and shadowBlur are not native in all LW chart versions, but we leave them out to prevent TS errors if they are not defined in the LineSeries options.
        });

        baselineSeriesRef.current = baselineSeries;
        aiSeriesRef.current = aiSeries;
        setIsChartReady(true);

        const handleResize = () => {
            chart.applyOptions({ width: chartContainerRef.current?.clientWidth });
        };

        window.addEventListener('resize', handleResize);

        return () => {
            window.removeEventListener('resize', handleResize);
            chart.remove();
        };
    }, []);

    // Effect to update chart real-time
    useEffect(() => {
        if (!isChartReady || !sim || !features) return;
        
        // Use unix timestamp in seconds for lightweight-charts
        const time = Math.floor(features.timestamp_ms / 1000) as any;

        try {
            baselineSeriesRef.current?.update({
                time,
                value: sim.baseline.equity
            });
            
            aiSeriesRef.current?.update({
                time,
                value: sim.ai_bot.equity
            });
        } catch (e) {
            // Ignore time errors
        }
    }, [sim, features, isChartReady]);

    if (!sim) {
        return (
            <div className="panel mt-4 min-h-[300px] flex items-center justify-center text-gray-500 font-mono">
                [Simulator Engine] Đang đợi dữ liệu PnL...
            </div>
        );
    }

    const formatPnL = (val: number) => {
        const sign = val >= 0 ? '+' : '-';
        return `${sign}$${formatPrice(Math.abs(val))}`;
    };

    const getPnLColor = (val: number) => val >= 0 ? 'text-emerald-400' : 'text-red-500';

    // Parse event log for highlighting
    const formatLog = (log: string) => {
        if (log.includes("HỦY LỆNH")) return <span className="text-red-500 font-bold">{log}</span>;
        if (log.includes("Gom thanh khoản")) return <span className="text-emerald-400 font-bold">{log}</span>;
        if (log.includes("Nới rộng Spread")) return <span className="text-yellow-400 font-bold">{log}</span>;
        return <span>{log}</span>;
    };

    // Inventory Progress Bar
    const renderInventoryBar = (inventory: number) => {
        // inventory from -0.5 to 0.5
        const max = 0.5;
        const width = Math.min(Math.abs(inventory) / max * 100, 100);
        const isLong = inventory >= 0;
        
        return (
            <div className="w-full bg-gray-800 rounded-full h-1.5 mt-2 flex relative overflow-hidden">
                <div className="w-1/2 h-full flex justify-end">
                    {!isLong && (
                        <div 
                            className="h-full bg-red-500 rounded-l-full transition-all duration-300" 
                            style={{ width: `${width}%` }} 
                        />
                    )}
                </div>
                <div className="w-1/2 h-full flex justify-start">
                    {isLong && (
                        <div 
                            className="h-full bg-emerald-500 rounded-r-full transition-all duration-300" 
                            style={{ width: `${width}%` }} 
                        />
                    )}
                </div>
                {/* Center marker */}
                <div className="absolute left-1/2 top-0 h-full w-[2px] bg-gray-600 -translate-x-1/2"></div>
            </div>
        );
    };

    return (
        <div className="panel mt-4">
            <h2 className="panel-title mb-6 text-white text-xl flex items-center">
                <span className="mr-2">⚔️</span> PnL Simulator Engine
            </h2>
            
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6 mb-6">
                {/* Baseline Stats */}
                <div className="bg-gray-900 rounded-xl p-5 border border-gray-700">
                    <div className="text-gray-400 text-sm font-bold uppercase tracking-wider mb-4 flex items-center">
                        <span className="w-2 h-2 rounded-full bg-gray-500 mr-2"></span>
                        Baseline Bot
                    </div>
                    <div className="flex justify-between items-end mb-3">
                        <div className="text-sm text-gray-500">Equity</div>
                        <div className="text-2xl font-bold font-mono tabular-nums text-gray-300">
                            ${formatPrice(sim.baseline.equity)}
                        </div>
                    </div>
                    <div className="flex justify-between items-end mb-3">
                        <div className="text-sm text-gray-500">PnL</div>
                        <div className={`font-mono tabular-nums font-bold text-xl ${getPnLColor(sim.baseline.realized_pnl)}`}>
                            {formatPnL(sim.baseline.realized_pnl)}
                        </div>
                    </div>
                    <div className="mt-4 pt-4 border-t border-gray-800">
                        <div className="flex justify-between items-end text-sm text-gray-500">
                            <div>Trades: <span className="font-mono tabular-nums text-gray-300">{sim.baseline.trade_count}</span></div>
                            <div>Inv: <span className="font-mono tabular-nums text-gray-300">{sim.baseline.inventory.toFixed(2)}</span> BTC</div>
                        </div>
                        {renderInventoryBar(sim.baseline.inventory)}
                    </div>
                </div>

                {/* AI Bot Stats */}
                <div className="bg-gray-900 rounded-xl p-5 border border-emerald-800 shadow-[0_0_20px_rgba(16,185,129,0.15)] relative overflow-hidden flex flex-col justify-between">
                    <div className="absolute top-0 right-0 bg-emerald-900 text-emerald-400 text-[10px] px-2 py-1 font-bold rounded-bl-lg uppercase tracking-wider">
                        Active
                    </div>
                    <div>
                        <div className="text-emerald-500 text-sm font-bold uppercase tracking-wider mb-4 flex items-center">
                            <span className="w-2 h-2 rounded-full bg-emerald-500 mr-2 animate-pulse"></span>
                            AI-Assisted Bot
                        </div>
                        <div className="flex justify-between items-end mb-3">
                            <div className="text-sm text-gray-500">Equity</div>
                            <div className="text-2xl font-bold font-mono tabular-nums text-emerald-300">
                                ${formatPrice(sim.ai_bot.equity)}
                            </div>
                        </div>
                        <div className="flex justify-between items-end mb-3">
                            <div className="text-sm text-gray-500">PnL</div>
                            <div className={`font-mono tabular-nums font-bold text-xl ${getPnLColor(sim.ai_bot.realized_pnl)}`}>
                                {formatPnL(sim.ai_bot.realized_pnl)}
                            </div>
                        </div>
                    </div>
                    <div className="mt-4 pt-4 border-t border-emerald-900/30">
                        <div className="flex justify-between items-end text-sm text-gray-500">
                            <div>Trades: <span className="font-mono tabular-nums text-emerald-300">{sim.ai_bot.trade_count}</span></div>
                            <div>Inv: <span className="font-mono tabular-nums text-emerald-300">{sim.ai_bot.inventory.toFixed(2)}</span> BTC</div>
                        </div>
                        {renderInventoryBar(sim.ai_bot.inventory)}
                    </div>
                </div>
                
                {/* Live Terminal & Execution Ticker */}
                <div className="col-span-1 md:col-span-2 bg-[#020617] rounded-xl border border-gray-800 font-mono text-sm relative shadow-inner flex flex-col overflow-hidden">
                    <div className="bg-[#0f172a] px-4 py-2 border-b border-gray-800 flex justify-between items-center">
                        <div className="text-[10px] text-gray-500 font-bold tracking-widest flex items-center">
                            <span className="w-1.5 h-1.5 rounded-full bg-blue-500 mr-2 animate-pulse"></span>
                            AI EXECUTION TICKER
                        </div>
                        <div className="text-[10px] text-gray-500 truncate ml-4">
                            STATUS: {sim.last_event ? formatLog(sim.last_event) : <span className="italic text-gray-600">Idle</span>}
                        </div>
                    </div>
                    
                    <div className="flex-1 overflow-hidden p-2 flex flex-col">
                        <div className="grid grid-cols-4 gap-2 px-2 py-1 border-b border-gray-800/50 text-[10px] text-gray-600 font-bold uppercase tracking-wider">
                            <div>Time</div>
                            <div>Action</div>
                            <div className="text-right">Price</div>
                            <div className="text-right">Qty</div>
                        </div>
                        <div className="flex-1 overflow-y-auto no-scrollbar pt-1 space-y-1">
                            <AnimatePresence>
                                {sim.ai_bot.recent_trades && sim.ai_bot.recent_trades.length > 0 ? (
                                    sim.ai_bot.recent_trades.slice(0, 10).map((t, i) => {
                                        const isBuy = t.action === 'BUY';
                                        return (
                                            <motion.div 
                                                key={`${t.timestamp}-${i}`}
                                                initial={{ opacity: 0, x: -20, backgroundColor: isBuy ? 'rgba(16,185,129,0.3)' : 'rgba(239,68,68,0.3)' }}
                                                animate={{ opacity: 1, x: 0, backgroundColor: 'rgba(0,0,0,0)' }}
                                                transition={{ duration: 0.5 }}
                                                className="grid grid-cols-4 gap-2 px-2 py-1 text-[11px] hover:bg-gray-800/30 rounded"
                                            >
                                                <div className="text-gray-500">{new Date(t.timestamp * 1000).toLocaleTimeString([], { hour12: false, fractionalSecondDigits: 1 })}</div>
                                                <div className={isBuy ? 'text-emerald-500 font-bold' : 'text-red-500 font-bold'}>{t.action}</div>
                                                <div className="text-right tabular-nums text-gray-300">${formatPrice(t.price)}</div>
                                                <div className="text-right tabular-nums text-gray-400">{t.qty}</div>
                                            </motion.div>
                                        );
                                    })
                                ) : (
                                    <div className="flex items-center justify-center h-full text-gray-700 italic text-xs">
                                        Waiting for liquidity...
                                    </div>
                                )}
                            </AnimatePresence>
                        </div>
                    </div>
                </div>
            </div>

            {/* Equity Chart */}
            <div className="bg-gray-900 rounded-xl p-5 border border-gray-800">
                <div className="text-gray-400 text-sm font-bold uppercase tracking-wider mb-4">Equity Curve Comparison</div>
                <div ref={chartContainerRef} className="w-full" />
            </div>
        </div>
    );
};
