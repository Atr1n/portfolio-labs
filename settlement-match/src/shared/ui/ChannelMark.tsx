import { Asterisk, Box, Store } from 'lucide-react';
import type { Channel } from '../../../domain/types.ts';

const marks = { Northstar: Asterisk, MarketLane: Store, Shopline: Box };

export function ChannelMark({ channel }: { channel: Channel }) {
  const Icon = marks[channel];
  return <span className={`channel-mark channel-mark--${channel.toLowerCase()}`}><Icon size={19} aria-hidden /></span>;
}
