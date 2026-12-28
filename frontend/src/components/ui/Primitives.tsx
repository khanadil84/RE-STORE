import React from 'react'
import { AlertTriangle, CheckCircle2, Info, Loader2, ShieldAlert, X, XCircle } from 'lucide-react'
import type { ToastMessage } from '../../types/restore'

export function BrandMark({ size = 28 }: { size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 32 32"
      fill="none"
      className="shrink-0"
      aria-hidden="true"
    >
      <rect width="32" height="32" rx="4" fill="#202124" stroke="#45474B" strokeWidth="1.25" />
      <path
        d="M8.5 8.5H19.5C22.1 8.5 24 10.4 24 13C24 15.6 22.1 17.5 19.5 17.5H13.2V23.5H8.5V8.5Z"
        fill="#FF8A32"
      />
      <rect x="15.5" y="19.5" width="8.5" height="4" fill="#F5F2ED" />
      <rect x="13.2" y="11.7" width="5.2" height="2.8" fill="#202124" />
    </svg>
  )
}

export function Panel({
  children,
  className = '',
  elevated = false,
}: {
  children: React.ReactNode
  className?: string
  elevated?: boolean
}) {
  return (
    <div
      className={`${
        elevated ? 'bg-[#383A3F]' : 'bg-[#303236]'
      } border border-[#45474B] rounded-[6px] ${className}`}
    >
      {children}
    </div>
  )
}

export type BadgeTone = 'accent' | 'warning' | 'success' | 'error' | 'neutral' | 'ai'

const BADGE_STYLES: Record<BadgeTone, string> = {
  accent: 'bg-[#FF8A32]/15 text-[#FF8A32] border-[#FF8A32]/40',
  warning: 'bg-[#F5B942]/15 text-[#F5B942] border-[#F5B942]/40',
  success: 'bg-[#55B987]/15 text-[#55B987] border-[#55B987]/40',
  error: 'bg-[#EF6461]/15 text-[#EF6461] border-[#EF6461]/40',
  neutral: 'bg-[#383A3F] text-[#B8B8B8] border-[#45474B]',
  ai: 'bg-[#FF8A32]/10 text-[#F5B942] border-[#FF8A32]/50 border-dashed',
}

export function StatusBadge({
  label,
  tone = 'neutral',
  dot = false,
  className = '',
}: {
  label: string
  tone?: BadgeTone
  dot?: boolean
  className?: string
}) {
  const dotColor =
    tone === 'success'
      ? 'bg-[#55B987]'
      : tone === 'warning' || tone === 'ai'
        ? 'bg-[#F5B942]'
        : tone === 'error'
          ? 'bg-[#EF6461]'
          : tone === 'accent'
            ? 'bg-[#FF8A32]'
            : 'bg-[#B8B8B8]'

  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2 py-0.5 text-[10px] font-semibold tracking-[0.08em] uppercase border rounded-[3px] font-mono-tech whitespace-nowrap ${BADGE_STYLES[tone]} ${className}`}
    >
      {dot && <span className={`w-1.5 h-1.5 rounded-full ${dotColor}`} />}
      {label}
    </span>
  )
}

export function MetricTile({
  label,
  value,
  sublabel,
  tone = 'neutral',
  icon: Icon,
  onClick,
}: {
  label: string
  value: string | number
  sublabel?: string
  tone?: 'accent' | 'warning' | 'success' | 'error' | 'neutral'
  icon: React.ComponentType<{ className?: string }>
  onClick?: () => void
}) {
  const accentColor =
    tone === 'accent'
      ? 'text-[#FF8A32]'
      : tone === 'warning'
        ? 'text-[#F5B942]'
        : tone === 'success'
          ? 'text-[#55B987]'
          : tone === 'error'
            ? 'text-[#EF6461]'
            : 'text-[#F5F2ED]'

  const borderTop =
    tone === 'accent'
      ? 'border-t-[#FF8A32]'
      : tone === 'warning'
        ? 'border-t-[#F5B942]'
        : tone === 'success'
          ? 'border-t-[#55B987]'
          : tone === 'error'
            ? 'border-t-[#EF6461]'
            : 'border-t-[#5A5C61]'

  const Wrapper = onClick ? 'button' : 'div'

  return (
    <Wrapper
      type={onClick ? 'button' : undefined}
      onClick={onClick}
      className={`text-left w-full bg-[#303236] border border-[#45474B] border-t-2 ${borderTop} rounded-[6px] p-4 transition-colors ${
        onClick ? 'hover:bg-[#383A3F] hover:border-[#5A5C61] cursor-pointer' : ''
      }`}
    >
      <div className="flex items-start justify-between gap-2 mb-3">
        <span className="text-[11px] font-medium uppercase tracking-[0.09em] text-[#B8B8B8]">
          {label}
        </span>
        <Icon className={`w-4 h-4 shrink-0 ${accentColor}`} />
      </div>
      <div className={`font-display text-3xl font-bold tracking-tight tabular-nums leading-none ${accentColor}`}>
        {value}
      </div>
      {sublabel && (
        <div className="mt-2 text-[11px] text-[#8D8E92] font-mono-tech truncate">{sublabel}</div>
      )}
    </Wrapper>
  )
}

export function SectionHeader({
  eyebrow,
  title,
  description,
  actions,
}: {
  eyebrow?: string
  title: string
  description?: string
  actions?: React.ReactNode
}) {
  return (
    <div className="flex flex-col md:flex-row md:items-end md:justify-between gap-4 pb-5 border-b border-[#45474B]">
      <div className="min-w-0">
        {eyebrow && (
          <div className="flex items-center gap-2 mb-1.5">
            <span className="w-4 h-[2px] bg-[#FF8A32]" />
            <span className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#FF8A32] font-mono-tech">
              {eyebrow}
            </span>
          </div>
        )}
        <h1 className="font-display text-2xl sm:text-3xl font-bold tracking-tight text-[#F5F2ED] leading-tight">
          {title}
        </h1>
        {description && (
          <p className="mt-1.5 text-sm text-[#B8B8B8] max-w-3xl leading-relaxed">{description}</p>
        )}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2.5 shrink-0">{actions}</div>}
    </div>
  )
}

export function EmptyState({
  icon: Icon,
  title,
  description,
  action,
}: {
  icon: React.ComponentType<{ className?: string }>
  title: string
  description: string
  action?: React.ReactNode
}) {
  return (
    <div className="flex flex-col items-center justify-center text-center py-12 px-6 bg-[#26282B] border border-dashed border-[#45474B] rounded-[6px]">
      <div className="w-11 h-11 rounded-[4px] bg-[#303236] border border-[#45474B] flex items-center justify-center mb-4">
        <Icon className="w-5 h-5 text-[#FF8A32]" />
      </div>
      <h3 className="font-display text-base font-semibold text-[#F5F2ED]">{title}</h3>
      <p className="mt-1.5 text-sm text-[#B8B8B8] max-w-md leading-relaxed">{description}</p>
      {action && <div className="mt-5">{action}</div>}
    </div>
  )
}

export function SafetyCallout({
  title,
  children,
  tone = 'warning',
}: {
  title: string
  children: React.ReactNode
  tone?: 'warning' | 'accent' | 'error'
}) {
  const styles =
    tone === 'error'
      ? 'bg-[#EF6461]/10 border-[#EF6461]/40 text-[#F5F2ED]'
      : tone === 'accent'
        ? 'bg-[#FF8A32]/10 border-[#FF8A32]/40 text-[#F5F2ED]'
        : 'bg-[#F5B942]/10 border-[#F5B942]/40 text-[#F5F2ED]'

  const iconColor =
    tone === 'error'
      ? 'text-[#EF6461]'
      : tone === 'accent'
        ? 'text-[#FF8A32]'
        : 'text-[#F5B942]'

  return (
    <div className={`flex items-start gap-3 px-4 py-3 rounded-[4px] border ${styles}`}>
      <ShieldAlert className={`w-4 h-4 shrink-0 mt-0.5 ${iconColor}`} />
      <div className="text-xs leading-relaxed">
        <div className={`font-semibold uppercase tracking-[0.06em] font-mono-tech mb-0.5 ${iconColor}`}>
          {title}
        </div>
        <div className="text-[#F5F2ED]/90">{children}</div>
      </div>
    </div>
  )
}

export function Spinner({ label }: { label?: string }) {
  return (
    <div className="inline-flex items-center gap-2 text-xs text-[#B8B8B8] font-mono-tech">
      <Loader2 className="w-3.5 h-3.5 animate-spin text-[#FF8A32]" />
      {label && <span>{label}</span>}
    </div>
  )
}

export function Modal({
  open,
  onClose,
  title,
  subtitle,
  children,
  maxWidth = 'max-w-xl',
}: {
  open: boolean
  onClose: () => void
  title: string
  subtitle?: string
  children: React.ReactNode
  maxWidth?: string
}) {
  if (!open) return null
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-[#18191B]/80"
      role="dialog"
      aria-modal="true"
      aria-label={title}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose()
      }}
    >
      <div
        className={`w-full ${maxWidth} bg-[#26282B] border border-[#5A5C61] rounded-[6px] shadow-2xl overflow-hidden`}
      >
        <div className="flex items-start justify-between gap-4 px-5 py-4 bg-[#303236] border-b border-[#45474B]">
          <div>
            <h2 className="font-display text-lg font-bold text-[#F5F2ED]">{title}</h2>
            {subtitle && <p className="text-xs text-[#B8B8B8] mt-0.5">{subtitle}</p>}
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1 text-[#B8B8B8] hover:text-[#F5F2ED] hover:bg-[#383A3F] rounded-[4px] transition-colors cursor-pointer"
            aria-label="Close dialog"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
        <div className="p-5 max-h-[80vh] overflow-y-auto">{children}</div>
      </div>
    </div>
  )
}

export function ToastStack({
  toasts,
  onDismiss,
}: {
  toasts: ToastMessage[]
  onDismiss: (id: string) => void
}) {
  if (toasts.length === 0) return null
  return (
    <div className="fixed bottom-4 right-4 z-[60] flex flex-col gap-2 w-full max-w-sm pointer-events-none px-4 sm:px-0">
      {toasts.map((toast) => {
        const Icon =
          toast.type === 'success'
            ? CheckCircle2
            : toast.type === 'error'
              ? XCircle
              : toast.type === 'warning'
                ? AlertTriangle
                : Info
        const accent =
          toast.type === 'success'
            ? 'border-l-[#55B987] text-[#55B987]'
            : toast.type === 'error'
              ? 'border-l-[#EF6461] text-[#EF6461]'
              : toast.type === 'warning'
                ? 'border-l-[#F5B942] text-[#F5B942]'
                : 'border-l-[#FF8A32] text-[#FF8A32]'

        return (
          <div
            key={toast.id}
            className={`pointer-events-auto flex items-start gap-3 p-3.5 bg-[#303236] border border-[#45474B] border-l-4 ${accent} rounded-[4px] shadow-xl`}
          >
            <Icon className="w-4 h-4 shrink-0 mt-0.5" />
            <div className="flex-1 min-w-0">
              <div className="text-xs font-semibold text-[#F5F2ED]">{toast.title}</div>
              {toast.message && (
                <div className="mt-0.5 text-[11px] text-[#B8B8B8] leading-snug">{toast.message}</div>
              )}
            </div>
            <button
              type="button"
              onClick={() => onDismiss(toast.id)}
              className="text-[#8D8E92] hover:text-[#F5F2ED] p-0.5 cursor-pointer"
              aria-label="Dismiss notification"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        )
      })}
    </div>
  )
}
