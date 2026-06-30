import { useEffect, useRef, useState } from 'react';
import { createChart, ColorType, LineSeries } from 'lightweight-charts';
import { useMarketStore } from '../../store';
import { formatPrice } from '../../lib/formatters';
import { motion, AnimatePresence } from 'framer-motion';

export const TradingConsole = () => {
    const sim = useMarketStore(state => state.sim);
    const features = useMarketStore(state => state.features);
    const chartContainerRef = useRef<HTMLDivElement>(null);
    const userSeriesRef = useRef<any>(null);

    const [isChartReady, setIsChartReady] = useState(false);
    const [limitPrice, setLimitPrice] = useState<string>('');
    const [orderQty, setOrderQty] = useState<string>('0.01');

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

        const userSeries = chart.addSeries(LineSeries, {
            color: '#10b981', // Neon Emerald for User Equity
            lineWidth: 3,
            title: 'My Equity',
        });

        userSeriesRef.current = userSeries;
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

    const lastTimeRef = useRef<number>(0);

    // Effect to update chart real-time
    useEffect(() => {
        if (!isChartReady || !sim || !features) return;
        
        // Use unix timestamp in seconds for lightweight-charts
        const time = Math.floor(features.timestamp_ms / 1000) as any;

        if (time > lastTimeRef.current) {
            try {
                userSeriesRef.current?.update({
                    time,
                    value: sim.user.equity
                });
                lastTimeRef.current = time;
            } catch (e) {
                // Ignore time errors
            }
        }
    }, [sim, features, isChartReady]);

    if (!sim) {
        return (
            <div className="panel mt-4 min-h-[300px] flex items-center justify-center text-gray-500 font-mono">
                [Trading Terminal] Đang kết nối AI Co-Pilot...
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
        if (log.includes("HỦY LỆNH") || log.includes("ALERT") || log.includes("đóng băng")) return <span className="text-red-500 font-bold">{log}</span>;
        if (log.includes("Tối ưu") || log.includes("MUA") || log.includes("BÁN")) return <span className="text-emerald-400 font-bold">{log}</span>;
        return <span className="text-blue-300">{log}</span>;
    };

    // Inventory Progress Bar
    const renderInventoryBar = (inventory: number) => {
        // inventory from -0.5 to 0.5
        const max = 0.5;
        const width = Math.min(Math.abs(inventory) / max * 100, 100);
        const isLong = inventory > 0;
        const isShort = inventory < 0;
        
        return (
            <div className="w-full bg-gray-800 rounded-full h-2 mt-2 flex relative overflow-hidden">
                <div className="w-1/2 h-full flex justify-end">
                    {isShort && (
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
                <div className="absolute left-1/2 top-0 h-full w-[2px] bg-gray-400 -translate-x-1/2"></div>
            </div>
        );
    };

    const sendCommand = async (type: string, payload: any) => {
        try {
            await fetch('http://localhost:8000/api/command', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ type, payload })
            });
        } catch (e) {
            console.error("Failed to send command", e);
        }
    };

    const handleLimitOrder = (action: 'BUY' | 'SELL') => {
        const price = parseFloat(limitPrice);
        const qty = parseFloat(orderQty);
        if (!isNaN(price) && !isNaN(qty) && price > 0 && qty > 0) {
            sendCommand(`LIMIT_${action}`, { price, qty });
            setLimitPrice(''); // Clear sau khi đặt
        }
    };

    const handleCancelOrder = (id: string) => {
        sendCommand('CANCEL_ORDER', id);
    };

    const fillAIPrices = () => {
        if (sim.ai_copilot) {
            // Lấy giá Bid trung bình nếu rỗng, hoặc để người dùng tự chọn. Ở đây ta điền giá Bid.
            setLimitPrice(sim.ai_copilot.recommended_bid.toFixed(2));
        }
    };

    return (
        <div className="panel mt-4">
            <div className="flex justify-between items-center mb-6">
                <h2 className="panel-title text-white text-xl flex items-center">
                    <span className="mr-2">⚡</span> AI-Assisted Trading Terminal
                </h2>
                
                {/* AI Guard Toggle */}
                <div className="flex items-center space-x-3 bg-gray-900 px-4 py-2 rounded-full border border-gray-700">
                    <span className="text-sm font-bold text-gray-300">AI CO-PILOT:</span>
                    <button 
                        onClick={() => sendCommand('TOGGLE_GUARD', !sim.user.ai_guard_active)}
                        className={`relative inline-flex h-6 w-11 items-center rounded-full transition-colors focus:outline-none ${sim.user.ai_guard_active ? 'bg-emerald-500' : 'bg-gray-600'}`}
                    >
                        <motion.span
                            layout
                            className={`inline-block h-4 w-4 transform rounded-full bg-white transition-transform ${sim.user.ai_guard_active ? 'translate-x-6' : 'translate-x-1'}`}
                        />
                    </button>
                    <span className={`text-xs font-bold ${sim.user.ai_guard_active ? 'text-emerald-400' : 'text-gray-500'}`}>
                        {sim.user.ai_guard_active ? 'ACTIVE' : 'INACTIVE'}
                    </span>
                </div>
            </div>
            
            <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 mb-6">
                {/* User Stats & Controls */}
                <div className="bg-gray-900 rounded-xl p-5 border border-gray-700 col-span-1 flex flex-col">
                    <div className="mb-4">
                        <div className="text-gray-400 text-sm font-bold uppercase tracking-wider mb-4 flex items-center">
                            👤 My Portfolio
                        </div>
                        <div className="flex justify-between items-end mb-2">
                            <div className="text-xs text-gray-500">Realized PnL</div>
                            <div className={`font-mono tabular-nums font-bold text-lg ${getPnLColor(sim.user.realized_pnl)}`}>
                                {formatPnL(sim.user.realized_pnl)}
                            </div>
                        </div>
                        <div className="flex justify-between items-end mb-3">
                            <div className="text-xs text-gray-500">Floating PnL</div>
                            <div className={`font-mono tabular-nums font-bold text-lg opacity-75 ${Math.abs(sim.user.inventory) < 1e-6 ? 'text-gray-500' : getPnLColor(sim.user.unrealized_pnl)}`}>
                                {Math.abs(sim.user.inventory) < 1e-6 ? '+$0.00' : formatPnL(sim.user.unrealized_pnl)}
                            </div>
                        </div>
                        <div className="mt-2 pt-3 border-t border-gray-800">
                            <div className="flex justify-between items-end text-xs text-gray-500 mb-1">
                                <div>Position: <span className="font-mono tabular-nums text-white text-sm">{sim.user.inventory.toFixed(2)} BTC</span></div>
                            </div>
                            {renderInventoryBar(sim.user.inventory)}
                        </div>
                    </div>

                    {/* Trading Controls */}
                    <div className="mt-auto border-t border-gray-800 pt-4">
                        <div className="flex justify-between text-xs text-gray-400 mb-2 font-bold uppercase">Market Order</div>
                        <div className="grid grid-cols-2 gap-2 mb-4">
                            <button onClick={() => sendCommand('MARKET_BUY', parseFloat(orderQty))} className="bg-emerald-600/20 hover:bg-emerald-600 border border-emerald-600 text-emerald-400 hover:text-white font-bold py-2 rounded text-xs transition-colors">
                                MUA NGAY
                            </button>
                            <button onClick={() => sendCommand('MARKET_SELL', parseFloat(orderQty))} className="bg-red-600/20 hover:bg-red-600 border border-red-600 text-red-400 hover:text-white font-bold py-2 rounded text-xs transition-colors">
                                BÁN NGAY
                            </button>
                        </div>

                        <div className="flex justify-between items-center text-xs text-gray-400 mb-2 font-bold uppercase">
                            <span>Limit Order</span>
                            <button onClick={fillAIPrices} className="text-[#a78bfa] hover:text-white transition-colors bg-[#a78bfa]/10 px-2 py-0.5 rounded border border-[#a78bfa]/30">Dùng Giá AI</button>
                        </div>
                        <div className="flex gap-2 mb-2">
                            <div className="flex-1 bg-gray-800 rounded px-3 py-2 flex items-center border border-gray-700">
                                <span className="text-gray-500 text-xs mr-2">Qty</span>
                                <input type="number" value={orderQty} onChange={e => setOrderQty(e.target.value)} className="bg-transparent w-full text-white text-sm font-mono outline-none" step="0.01" />
                            </div>
                            <div className="flex-1 bg-gray-800 rounded px-3 py-2 flex items-center border border-gray-700">
                                <span className="text-gray-500 text-xs mr-2">$</span>
                                <input type="number" value={limitPrice} onChange={e => setLimitPrice(e.target.value)} placeholder="Giá chờ" className="bg-transparent w-full text-white text-sm font-mono outline-none" step="0.1" />
                            </div>
                        </div>
                        <div className="grid grid-cols-2 gap-2">
                            <button onClick={() => handleLimitOrder('BUY')} className="bg-emerald-600 hover:bg-emerald-500 text-white font-bold py-2 rounded text-xs transition-colors shadow-[0_0_10px_rgba(16,185,129,0.2)]">
                                ĐẶT MUA
                            </button>
                            <button onClick={() => handleLimitOrder('SELL')} className="bg-red-600 hover:bg-red-500 text-white font-bold py-2 rounded text-xs transition-colors shadow-[0_0_10px_rgba(239,68,68,0.2)]">
                                ĐẶT BÁN
                            </button>
                        </div>
                    </div>
                </div>

                {/* Live Terminal & Execution Ticker */}
                <div className="lg:col-span-2 flex flex-col gap-4">
                    {/* Event Log */}
                    <div className="bg-[#020617] rounded-xl border border-gray-800 font-mono text-sm relative shadow-inner flex flex-col overflow-hidden h-[150px]">
                        <div className="bg-[#0f172a] px-4 py-2 border-b border-gray-800 flex flex-col justify-center">
                            <div className="text-[10px] text-gray-500 font-bold tracking-widest flex items-center mb-1">
                                <span className="w-1.5 h-1.5 rounded-full bg-blue-500 mr-2 animate-pulse"></span>
                                AI CO-PILOT COMMAND LOGS
                            </div>
                            <div className="text-xs text-gray-300 truncate font-semibold">
                                {sim.last_event ? formatLog(sim.last_event) : <span className="italic text-gray-600">Idle</span>}
                            </div>
                        </div>
                        
                        <div className="flex-1 overflow-y-auto p-2 space-y-1 no-scrollbar">
                            <AnimatePresence>
                                {sim.user.recent_trades && sim.user.recent_trades.length > 0 ? (
                                    sim.user.recent_trades.slice(0, 4).map((t, i) => {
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
                                    <div className="flex items-center justify-center h-full text-gray-700 italic text-xs">Chưa có giao dịch nào...</div>
                                )}
                            </AnimatePresence>
                        </div>
                    </div>

                    {/* Active Limit Orders */}
                    <div className="bg-[#020617] rounded-xl border border-gray-800 font-mono text-sm relative shadow-inner flex flex-col overflow-hidden h-[150px]">
                        <div className="bg-[#0f172a] px-4 py-2 border-b border-gray-800 flex justify-between items-center">
                            <div className="text-[10px] text-gray-500 font-bold tracking-widest flex items-center">
                                <span className="w-1.5 h-1.5 rounded-full bg-yellow-500 mr-2"></span>
                                ACTIVE LIMIT ORDERS ({sim.user.active_orders?.length || 0})
                            </div>
                        </div>
                        <div className="flex-1 overflow-y-auto p-2 no-scrollbar">
                            {sim.user.active_orders && sim.user.active_orders.length > 0 ? (
                                <div className="space-y-1">
                                    <AnimatePresence>
                                        {sim.user.active_orders.map(order => (
                                            <motion.div 
                                                key={order.id}
                                                initial={{ opacity: 0, height: 0 }}
                                                animate={{ opacity: 1, height: 'auto' }}
                                                exit={{ opacity: 0, scale: 0.95, backgroundColor: 'rgba(239,68,68,0.3)' }}
                                                className="flex justify-between items-center bg-gray-900/50 px-3 py-1.5 rounded border border-gray-800 text-[11px]"
                                            >
                                                <div className="flex items-center gap-3">
                                                    <span className={order.action === 'BUY' ? 'text-emerald-500 font-bold' : 'text-red-500 font-bold'}>{order.action}</span>
                                                    <span className="text-gray-400">{order.qty} BTC</span>
                                                    <span className="text-gray-300 font-bold">@ ${formatPrice(order.price)}</span>
                                                </div>
                                                <button onClick={() => handleCancelOrder(order.id)} className="text-gray-500 hover:text-red-400 bg-gray-800 hover:bg-red-900/30 px-2 py-0.5 rounded transition-colors">
                                                    Hủy
                                                </button>
                                            </motion.div>
                                        ))}
                                    </AnimatePresence>
                                </div>
                            ) : (
                                <div className="flex items-center justify-center h-full text-gray-700 italic text-xs">Không có lệnh đang treo</div>
                            )}
                        </div>
                    </div>
                </div>
            </div>

            {/* Equity Chart */}
            <div className="bg-gray-900 rounded-xl p-5 border border-gray-800">
                <div className="text-gray-400 text-sm font-bold uppercase tracking-wider mb-4">My Equity Curve</div>
                <div ref={chartContainerRef} className="w-full" />
            </div>
        </div>
    );
};
