"use client";

import { useState, useEffect, useRef } from "react";
import ProtectedRoute from "@/components/ProtectedRoute";
import Navbar from "@/components/Navbar";
import Footer from "@/components/Footer";
import StockChart from "@/components/StockChart";
import RecommendationCard from "@/components/RecommendationCard";
import AgentWeights from "@/components/AgentWeights";
import AgentScores from "@/components/AgentScores";
import XAIExplanation from "@/components/XAIExplanation";
import {
  analyzeStockApi,
  searchSymbolsApi,
  type SymbolSearchResult,
} from "@/lib/api";
import { Search, Sparkles, RefreshCw, Cpu, AlertCircle } from "lucide-react";

const QUICK_TICKERS = [
  "RELIANCE",
  "NIFTY 50",
  "NIFTY BANK",
  "NIFTY SMALLCAP",
  "TCS",
  "INFY",
  "HDFCBANK",
  "ICICIBANK",
  "TATAMOTORS",
  "SBIN",
  "SUZLON",
  "ZOMATO",
  "CDSL",
  "NVDA",
  "AAPL",
];

export default function DashboardPage() {
  const [ticker, setTicker] = useState("RELIANCE");
  const [searchInput, setSearchInput] = useState("RELIANCE");
  const [analysisData, setAnalysisData] = useState<any>(null);
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Autocomplete state
  const [suggestions, setSuggestions] = useState<SymbolSearchResult[]>([]);
  const [isSearching, setIsSearching] = useState(false);
  const [showDropdown, setShowDropdown] = useState(false);
  const searchBoxRef = useRef<HTMLDivElement>(null);

  const handleRunAnalysis = async (symbolToAnalyze: string) => {
    const target = symbolToAnalyze.trim().toUpperCase();
    if (!target) return;

    setShowDropdown(false);
    setTicker(target);
    setIsAnalyzing(true);
    setError(null);

    try {
      const result = await analyzeStockApi(target);
      setAnalysisData(result);
    } catch (err: any) {
      console.error("Analysis error:", err);
      setError(err.message || `Failed to run multi-agent analysis for ${target}`);
    } finally {
      setIsAnalyzing(false);
    }
  };

  // Initial load
  useEffect(() => {
    handleRunAnalysis("RELIANCE");
  }, []);

  // Close dropdown when clicking outside
  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (
        searchBoxRef.current &&
        !searchBoxRef.current.contains(e.target as Node)
      ) {
        setShowDropdown(false);
      }
    };
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  // Debounced live symbol search
  useEffect(() => {
    const query = searchInput.trim();
    if (query.length < 2 || !showDropdown) {
      setSuggestions([]);
      setIsSearching(false);
      return;
    }

    const timer = setTimeout(async () => {
      setIsSearching(true);
      try {
        const res = await searchSymbolsApi(query);
        setSuggestions(res?.results || []);
      } catch {
        setSuggestions([]);
      } finally {
        setIsSearching(false);
      }
    }, 280);

    return () => clearTimeout(timer);
  }, [searchInput, showDropdown]);

  const handleSelectSuggestion = (item: SymbolSearchResult) => {
    setSearchInput(item.symbol);
    setShowDropdown(false);
    setSuggestions([]);
    handleRunAnalysis(item.symbol);
  };

  const handleSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (searchInput.trim()) {
      handleRunAnalysis(searchInput);
    }
  };

  return (
    <ProtectedRoute>
      <div className="flex min-h-screen flex-col bg-[#0b0f17] font-sans text-slate-100 selection:bg-cyan-500/30 selection:text-cyan-200">
        <Navbar />

        <main className="mx-auto w-full max-w-[1800px] flex-1 space-y-6 px-4 py-6 lg:px-7">
          {/* Header Controls & Search Bar */}
          <div className="space-y-4 rounded-xl border border-slate-800/90 bg-slate-900/50 p-4 backdrop-blur-md">
            {/* Top Row: Title & Fixed-Width Search Bar */}
            <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
              <div className="flex shrink-0 items-center gap-3">
                <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-cyan-500/30 bg-cyan-500/10 text-cyan-300">
                  <Cpu className="h-5 w-5" />
                </div>
                <div>
                  <h1 className="font-mono text-sm font-extrabold uppercase tracking-wider text-slate-100">
                    Multi-Agent Intelligence Console
                  </h1>
                  <p className="text-[11px] text-slate-400">
                    Target Asset:{" "}
                    <span className="font-mono font-bold text-cyan-300">
                      {ticker}
                    </span>
                  </p>
                </div>
              </div>

              {/* Search Form with Autocomplete Dropdown */}
              <form
                onSubmit={handleSearchSubmit}
                className="flex w-full shrink-0 items-center gap-2 md:w-[460px] lg:w-[520px]"
              >
                <div ref={searchBoxRef} className="relative min-w-0 flex-1">
                  <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                  <input
                    type="text"
                    value={searchInput}
                    onFocus={() => setShowDropdown(true)}
                    onKeyDown={(e) => {
                      if (e.key === "Escape") setShowDropdown(false);
                    }}
                    onChange={(e) => {
                      setSearchInput(e.target.value.toUpperCase());
                      setShowDropdown(true);
                    }}
                    placeholder="Search any NSE stock or name (e.g. TATA STEEL)..."
                    className="h-10 w-full rounded-xl border border-slate-700/80 bg-slate-950/90 pl-10 pr-9 font-mono text-xs font-medium tracking-wide text-slate-100 placeholder-slate-500 transition focus:border-cyan-400 focus:outline-none focus:ring-2 focus:ring-cyan-500/20"
                  />
                  {searchInput && (
                    <button
                      type="button"
                      onClick={() => {
                        setSearchInput("");
                        setSuggestions([]);
                        setShowDropdown(false);
                      }}
                      aria-label="Clear ticker"
                      className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded-md px-1.5 py-0.5 font-mono text-[10px] text-slate-400 transition hover:bg-slate-800 hover:text-slate-200"
                    >
                      ✕
                    </button>
                  )}

                  {/* Autocomplete Dropdown */}
                  {showDropdown && searchInput.trim().length >= 2 && (
                    <div className="absolute left-0 right-0 top-12 z-50 max-h-72 overflow-y-auto rounded-xl border border-slate-700/90 bg-slate-950/95 p-1.5 shadow-2xl backdrop-blur-md">
                      {isSearching ? (
                        <div className="flex items-center gap-2 px-3 py-2.5 font-mono text-[11px] text-slate-400">
                          <RefreshCw className="h-3.5 w-3.5 animate-spin text-cyan-400" />
                          <span>Searching NSE / BSE...</span>
                        </div>
                      ) : suggestions.length > 0 ? (
                        suggestions.map((item) => (
                          <button
                            key={item.symbol}
                            type="button"
                            onClick={() => handleSelectSuggestion(item)}
                            className="flex w-full items-center justify-between gap-3 rounded-lg px-3 py-2 text-left transition hover:bg-slate-800/80"
                          >
                            <div className="min-w-0">
                              <div className="font-mono text-xs font-bold text-cyan-300">
                                {item.symbol}
                              </div>
                              <div className="truncate text-[11px] text-slate-400">
                                {item.name}
                              </div>
                            </div>
                            <span className="shrink-0 rounded border border-slate-700 bg-slate-900 px-1.5 py-0.5 font-mono text-[9px] font-semibold uppercase text-slate-300">
                              {item.exchange || item.type}
                            </span>
                          </button>
                        ))
                      ) : (
                        <div className="px-3 py-2.5 font-mono text-[11px] text-slate-500">
                          No matching stocks found — press Analyze to try directly
                        </div>
                      )}
                    </div>
                  )}
                </div>

                <button
                  type="submit"
                  disabled={isAnalyzing || !searchInput.trim()}
                  className="flex h-10 min-w-[118px] shrink-0 items-center justify-center gap-1.5 whitespace-nowrap rounded-xl border border-cyan-500/30 bg-gradient-to-r from-cyan-500 to-blue-600 px-4 font-mono text-xs font-bold text-slate-950 shadow-[0_0_15px_rgba(34,211,238,0.2)] transition hover:from-cyan-400 hover:to-blue-500 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {isAnalyzing ? (
                    <>
                      <RefreshCw className="h-3.5 w-3.5 animate-spin" />
                      <span>Analyzing...</span>
                    </>
                  ) : (
                    <>
                      <Sparkles className="h-3.5 w-3.5" />
                      <span>Analyze</span>
                    </>
                  )}
                </button>
              </form>
            </div>

            {/* Bottom Row: Dedicated Quick Assets Bar */}
            <div className="flex flex-wrap items-center gap-1.5 border-t border-slate-800/70 pt-3">
              <span className="mr-1.5 font-mono text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                Quick Assets:
              </span>
              {QUICK_TICKERS.map((t) => (
                <button
                  key={t}
                  type="button"
                  onClick={() => {
                    setSearchInput(t);
                    handleRunAnalysis(t);
                  }}
                  className={`rounded-md border px-2.5 py-1 font-mono text-[10px] font-bold transition ${
                    ticker === t
                      ? "border-cyan-500/50 bg-cyan-500/15 text-cyan-300 shadow-[0_0_10px_rgba(34,211,238,0.12)]"
                      : "border-slate-800 bg-slate-950/50 text-slate-400 hover:border-slate-600 hover:text-slate-200"
                  }`}
                >
                  {t}
                </button>
              ))}
            </div>
          </div>

          {error && (
            <div className="flex items-center gap-2 rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 font-mono text-xs text-rose-300">
              <AlertCircle className="h-4 w-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          {/* Main Grid Section */}
          <div className="grid gap-6 lg:grid-cols-12">
            {/* Left Column (Chart & Overview) */}
            <div className="space-y-6 lg:col-span-7">
              <StockChart ticker={ticker} />

              {analysisData && (
                <AgentScores contributions={analysisData.agent_contributions} />
              )}
            </div>

            {/* Right Column (Verdict & Dynamic Weights) */}
            <div className="space-y-6 lg:col-span-5">
              {isAnalyzing ? (
                <div className="flex h-64 flex-col items-center justify-center rounded-xl border border-slate-800 bg-slate-900/40 p-6 text-center text-slate-400">
                  <RefreshCw className="h-8 w-8 animate-spin text-cyan-400" />
                  <p className="mt-3 font-mono text-xs font-semibold text-slate-300">
                    Executing 5 Specialized Agent Models...
                  </p>
                  <p className="mt-1 text-[11px] text-slate-500">
                    Computing News, Technical, Risk, Macro & Fundamental drivers
                    for {ticker}
                  </p>
                </div>
              ) : (
                <>
                  <RecommendationCard
                    action={analysisData?.action || "HOLD"}
                    confidence={analysisData?.confidence || 0}
                    weightedScore={analysisData?.weighted_score || 0}
                    marketRegime={analysisData?.market_regime || "neutral"}
                    price={analysisData?.price_at_recommendation}
                    timestamp={analysisData?.timestamp}
                  />

                  <AgentWeights weights={analysisData?.dynamic_weights} />
                </>
              )}
            </div>
          </div>

          {/* Bottom Full XAI Explanation */}
          {analysisData?.xai_explanation && (
            <XAIExplanation
              explanation={analysisData.xai_explanation}
              ticker={ticker}
            />
          )}
        </main>

        <Footer />
      </div>
    </ProtectedRoute>
  );
}