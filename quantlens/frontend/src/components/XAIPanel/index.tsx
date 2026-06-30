import { useMarketStore } from '../../store';
import { motion, AnimatePresence } from 'framer-motion';

export const XAIPanel = () => {
    const ai = useMarketStore(state => state.ai);

    if (!ai) {
        return (
            <div className="panel mt-4">
                <h2 className="panel-title mb-4">AI Rationale (XAI Engine)</h2>
                <div className="text-gray-400 font-mono text-base">Waiting for signals...</div>
            </div>
        );
    }

    const { top_drivers, regime } = ai;

    const isCritical = regime === 'Critical' || regime === 'Risky';
    
    return (
        <div className="panel mt-4 flex flex-col min-h-[220px]">
            <div className="flex justify-between items-center mb-4">
                <h2 className="panel-title mb-0 text-white text-lg">AI Rationale (XAI Engine)</h2>
                <div className="flex space-x-2">
                    <span className="w-4 h-4 rounded-full bg-red-500 animate-pulse"></span>
                    <span className="w-4 h-4 rounded-full bg-yellow-500"></span>
                    <span className="w-4 h-4 rounded-full bg-green-500"></span>
                </div>
            </div>
            
            <div className="flex-1 overflow-y-auto bg-gray-900 rounded-lg p-6 border border-gray-700 font-mono text-base relative shadow-inner">
                {/* Terminal Header */}
                <div className="text-gray-300 mb-4 border-b border-gray-700 pb-3 flex justify-between font-bold text-lg">
                    <span>&gt; tail -f /var/log/xai_drivers.log</span>
                    <span className={isCritical ? "text-red-400" : "text-emerald-400"}>[SYSTEM ACTIVE]</span>
                </div>
                
                {/* Driver List with AnimatePresence */}
                <div className="space-y-4 pb-8">
                    <AnimatePresence mode="popLayout">
                        {top_drivers.length === 0 ? (
                            <motion.div
                                key="empty"
                                initial={{ opacity: 0 }}
                                animate={{ opacity: 1 }}
                                exit={{ opacity: 0 }}
                                className="text-gray-400 italic text-lg"
                            >
                                No significant anomalies detected. Market is behaving normally.
                            </motion.div>
                        ) : (
                            top_drivers.map((driver) => {
                                // Simple styling based on content
                                const isWarning = driver.includes('⚠️');
                                const textColor = isWarning ? 'text-yellow-300 font-bold' : 'text-blue-300';
                                const glowClass = isWarning ? 'drop-shadow-[0_0_10px_rgba(250,204,21,0.8)]' : '';

                                return (
                                    <motion.div
                                        key={driver}
                                        initial={{ opacity: 0, x: -30 }}
                                        animate={{ opacity: 1, x: 0 }}
                                        exit={{ opacity: 0, x: 30 }}
                                        transition={{ duration: 0.4 }}
                                        className={`${textColor} ${glowClass} break-words text-lg leading-relaxed flex items-start`}
                                    >
                                        <span className="text-gray-500 mr-4 font-normal whitespace-nowrap">[{new Date().toLocaleTimeString()}]</span>
                                        <span>{driver}</span>
                                    </motion.div>
                                );
                            })
                        )}
                    </AnimatePresence>
                </div>
                
                {/* Blinking Cursor */}
                <div className="absolute bottom-4 left-6 flex items-center">
                    <span className="text-gray-300 mr-2 font-bold text-lg">&gt;</span>
                    <motion.div 
                        animate={{ opacity: [1, 0] }} 
                        transition={{ repeat: Infinity, duration: 0.8 }}
                        className="w-4 h-6 bg-gray-300"
                    />
                </div>
            </div>
        </div>
    );
};
