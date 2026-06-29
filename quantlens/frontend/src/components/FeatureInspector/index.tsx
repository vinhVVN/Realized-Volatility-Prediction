import { memo } from 'react';
import { useMarketStore } from '../../store';
import { motion, AnimatePresence } from 'framer-motion';

import { formatPrice, formatMicroRate, formatImbalance } from '../../lib/formatters';

// Component to animate number changes
const AnimatedValue = ({ value, formatter = (v: number) => v.toFixed(2), prefix = '', suffix = '' }: { value: number, formatter?: (v: number) => string, prefix?: string, suffix?: string }) => {
    return (
        <AnimatePresence mode="popLayout">
            <motion.span
                key={value}
                initial={{ y: -10, opacity: 0 }}
                animate={{ y: 0, opacity: 1 }}
                exit={{ y: 10, opacity: 0 }}
                transition={{ duration: 0.2 }}
                style={{ display: 'inline-block' }}
            >
                {prefix}{formatter(value)}{suffix}
            </motion.span>
        </AnimatePresence>
    );
};

export const FeatureInspector = memo(() => {
    const features = useMarketStore(state => state.features);

    if (!features) {
        return (
            <div className="panel">
                <h2 className="panel-title">Microstructure Features</h2>
                <div style={{ color: 'var(--text-muted)' }}>Waiting for data...</div>
            </div>
        );
    }

    const { wap, spread_rel, volume_imbalance, realized_volatility } = features;

    // Imbalance color: + is green (buy pressure), - is red (sell pressure)
    const imbalanceClass = volume_imbalance > 0 ? 'up' : volume_imbalance < 0 ? 'down' : '';

    return (
        <div className="panel">
            <h2 className="panel-title">Microstructure Features</h2>
            <div className="feature-grid">
                
                <div className="feature-card">
                    <div className="feature-label">Weighted Average Price (WAP)</div>
                    <div className="feature-value">
                        <AnimatedValue value={wap} prefix="$" formatter={formatPrice} />
                    </div>
                </div>

                <div className="feature-card">
                    <div className="feature-label">Bid/Ask Spread</div>
                    <div className="feature-value" style={{ color: 'var(--accent-blue)' }}>
                        <AnimatedValue value={spread_rel} formatter={formatMicroRate} />
                    </div>
                </div>

                <div className="feature-card">
                    <div className="feature-label">Volume Imbalance</div>
                    <div className={`feature-value ${imbalanceClass}`}>
                        <AnimatedValue value={volume_imbalance} prefix={volume_imbalance > 0 ? '+' : ''} formatter={formatImbalance} />
                    </div>
                </div>

                <div className="feature-card">
                    <div className="feature-label">Realized Volatility (10m)</div>
                    <div className="feature-value" style={{ color: '#a78bfa' }}>
                        <AnimatedValue value={realized_volatility} formatter={formatMicroRate} />
                    </div>
                </div>

            </div>
        </div>
    );
});
