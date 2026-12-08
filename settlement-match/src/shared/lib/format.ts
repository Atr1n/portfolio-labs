const currency = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' });
const date = new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' });
const fullDate = new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC' });
const timestamp = new Intl.DateTimeFormat('en-US', { dateStyle: 'medium', timeStyle: 'short' });

export const money = (cents: number) => currency.format(cents / 100);
export const shortDate = (value: string) => date.format(new Date(value));
export const longDate = (value: string) => fullDate.format(new Date(value));
export const dateTime = (value: string) => timestamp.format(new Date(value));
export const percent = (score: number) => `${Math.round(score * 100)}%`;
