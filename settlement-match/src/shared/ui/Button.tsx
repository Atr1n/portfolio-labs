import type { ButtonHTMLAttributes, PropsWithChildren } from 'react';

type Props = PropsWithChildren<ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: 'primary' | 'secondary' | 'ghost';
}>;

export function Button({ variant = 'secondary', type = 'button', className = '', children, ...props }: Props) {
  return (
    <button type={type} className={`button button--${variant} ${className}`} {...props}>{children}</button>
  );
}
