import React, { useState } from 'react'
import { CheckCircle2, Palette, RefreshCw, Server, ShieldCheck } from 'lucide-react'
import { useRestore } from '../context/RestoreContext'
import { formatTimestamp } from '../lib/format'
import {
  Panel,
  SectionHeader,
  Spinner,
  StatusBadge,
} from '../components/ui/Primitives'

const PALETTE = [
  { name: 'Main Background', hex: '#202124' },
  { name: 'Secondary Background', hex: '#26282B' },
  { name: 'Card Surfaces', hex: '#303236' },
  { name: 'Elevated Surfaces', hex: '#383A3F' },
  { name: 'Primary Accent', hex: '#FF8A32' },
  { name: 'Secondary Accent', hex: '#F5B942' },
  { name: 'Primary Text', hex: '#F5F2ED' },
  { name: 'Secondary Text', hex: '#B8B8B8' },
  { name: 'Success', hex: '#55B987' },
  { name: 'Error', hex: '#EF6461' },
  { name: 'Borders', hex: '#45474B' },
]

export function SettingsView() {
  const {
    apiBaseUrl,
    updateApiBaseUrl,
    connectionState,
    health,
    lastHealthCheck,
    refreshHealth,
  } = useRestore()

  const [urlInput, setUrlInput] = useState(apiBaseUrl)
  const [testing, setTesting] = useState(false)

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault()
    setTesting(true)
    await updateApiBaseUrl(urlInput)
    setTesting(false)
  }

  return (
    <div className="space-y-6">
      <SectionHeader
        eyebrow="System Diagnostics & Policy"
        title="Settings"
        description="Configure backend API connectivity, inspect live FastAPI health telemetry, and review enforced RE:STORE safety invariants."
      />

      {/* API Connection */}
      <Panel className="p-5 space-y-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-[4px] bg-[#202124] border border-[#45474B] flex items-center justify-center">
              <Server className="w-4 h-4 text-[#FF8A32]" />
            </div>
            <div>
              <h2 className="font-display text-base font-bold text-[#F5F2ED]">
                Backend API Endpoint
              </h2>
              <p className="text-xs text-[#B8B8B8]">
                Leave blank to use Vite dev proxy (<span className="font-mono-tech">/api → http://127.0.0.1:8000</span>).
              </p>
            </div>
          </div>

          <StatusBadge
            label={
              connectionState === 'connected'
                ? 'HEALTHY'
                : connectionState === 'checking'
                  ? 'CHECKING'
                  : 'OFFLINE'
            }
            tone={
              connectionState === 'connected'
                ? 'success'
                : connectionState === 'checking'
                  ? 'warning'
                  : 'error'
            }
            dot
          />
        </div>

        <form onSubmit={handleSave} className="flex flex-col sm:flex-row gap-2.5">
          <input
            type="text"
            value={urlInput}
            onChange={(e) => setUrlInput(e.target.value)}
            placeholder="http://127.0.0.1:8000 (blank = Vite proxy)"
            className="flex-1 px-3.5 py-2 bg-[#202124] border border-[#45474B] focus:border-[#FF8A32] rounded-[4px] text-xs font-mono-tech text-[#F5F2ED] placeholder:text-[#8D8E92] outline-none"
          />
          <button
            type="submit"
            disabled={testing}
            className="inline-flex items-center justify-center gap-2 px-4 py-2 text-xs font-semibold bg-[#FF8A32] hover:bg-[#FF9C4D] text-[#202124] rounded-[4px] cursor-pointer shrink-0"
          >
            {testing ? <Spinner label="Testing…" /> : 'Save & Test'}
          </button>
          <button
            type="button"
            onClick={() => void refreshHealth()}
            className="inline-flex items-center justify-center gap-1.5 px-3.5 py-2 text-xs font-medium bg-[#26282B] hover:bg-[#383A3F] border border-[#45474B] text-[#F5F2ED] rounded-[4px] cursor-pointer shrink-0"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            Ping /health
          </button>
        </form>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs pt-3 border-t border-[#45474B]">
          <div className="p-3 bg-[#26282B] border border-[#45474B] rounded-[4px]">
            <div className="text-[10px] font-mono-tech uppercase text-[#8D8E92]">Service Name</div>
            <div className="mt-1 font-mono-tech text-[#F5F2ED]">
              {health?.service || '—'}
            </div>
          </div>
          <div className="p-3 bg-[#26282B] border border-[#45474B] rounded-[4px]">
            <div className="text-[10px] font-mono-tech uppercase text-[#8D8E92]">Health Status</div>
            <div className="mt-1 font-mono-tech text-[#F5F2ED]">
              {health?.status || 'Unreachable'}
            </div>
          </div>
          <div className="p-3 bg-[#26282B] border border-[#45474B] rounded-[4px]">
            <div className="text-[10px] font-mono-tech uppercase text-[#8D8E92]">Last Checked</div>
            <div className="mt-1 font-mono-tech text-[#F5F2ED]">
              {formatTimestamp(lastHealthCheck)}
            </div>
          </div>
        </div>
      </Panel>

      {/* Enforced safety invariants */}
      <Panel className="p-5">
        <div className="flex items-center gap-2 mb-4">
          <ShieldCheck className="w-4 h-4 text-[#55B987]" />
          <h2 className="font-display text-base font-bold text-[#F5F2ED]">
            Enforced Safety &amp; Truthfulness Policies
          </h2>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
          {[
            {
              title: 'Zero Fabricated Telemetry',
              desc: 'Every metric, activity entry, and plan field originates strictly from live FastAPI responses or displays an honest empty state.',
            },
            {
              title: 'Explicit Consent Before AI Processing',
              desc: 'POST /api/evidence/{id}/process is gated behind an unchecked confirmation modal requiring explicit user consent.',
            },
            {
              title: 'Unverified Default Evidence',
              desc: 'Uploaded files and Sarvam Document AI parsed blocks remain permanently labeled UNVERIFIED until human review.',
            },
            {
              title: 'Non-Execution Approval Gate',
              desc: 'Approvals authorize actions only (execution: NOT_EXECUTED). No external submissions happen automatically.',
            },
          ].map((item) => (
            <div
              key={item.title}
              className="p-3.5 bg-[#26282B] border border-[#45474B] rounded-[4px] flex items-start gap-2.5"
            >
              <CheckCircle2 className="w-4 h-4 text-[#55B987] shrink-0 mt-0.5" />
              <div>
                <div className="font-semibold text-[#F5F2ED]">{item.title}</div>
                <p className="mt-1 text-[#B8B8B8] leading-relaxed">{item.desc}</p>
              </div>
            </div>
          ))}
        </div>
      </Panel>

      {/* Design system manifest */}
      <Panel className="p-5">
        <div className="flex items-center gap-2 mb-4">
          <Palette className="w-4 h-4 text-[#FF8A32]" />
          <h2 className="font-display text-base font-bold text-[#F5F2ED]">
            Charcoal + Orange Design System Tokens
          </h2>
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6 gap-2.5">
          {PALETTE.map((swatch) => (
            <div
              key={swatch.hex}
              className="bg-[#26282B] border border-[#45474B] rounded-[4px] overflow-hidden"
            >
              <div className="h-10 w-full border-b border-[#45474B]" style={{ backgroundColor: swatch.hex }} />
              <div className="p-2">
                <div className="text-[10px] font-medium text-[#F5F2ED] truncate">{swatch.name}</div>
                <div className="text-[10px] font-mono-tech text-[#8D8E92]">{swatch.hex}</div>
              </div>
            </div>
          ))}
        </div>
      </Panel>
    </div>
  )
}
