import {
  Component, Input, OnChanges, SimpleChanges,
  ElementRef, ViewChild, AfterViewInit, OnDestroy
} from '@angular/core';
import { CommonModule } from '@angular/common';
import { ChartData } from '../../models/api.models';
import { Chart, registerables } from 'chart.js';

Chart.register(...registerables);

type ChartKind = 'bar' | 'pie' | 'doughnut' | 'line' | 'area' | 'histogram' | 'scatter' | 'radar';

interface TypeOption { key: ChartKind; label: string; }

@Component({
  selector: 'app-chart-viewer',
  standalone: true,
  imports: [CommonModule],
  templateUrl: './chart-viewer.component.html',
  styleUrls: ['./chart-viewer.component.css']
})
export class ChartViewerComponent implements OnChanges, AfterViewInit, OnDestroy {
  @Input({ required: true }) chartData!: ChartData;
  @Input() height = 270;

  @ViewChild('chartCanvas') chartCanvas!: ElementRef<HTMLCanvasElement>;

  private chart: Chart | null = null;
  activeType: ChartKind = 'bar';

  readonly TYPE_OPTIONS: TypeOption[] = [
    { key: 'bar',       label: 'Bar'       },
    { key: 'histogram', label: 'Histogram' },
    { key: 'line',      label: 'Line'      },
    { key: 'area',      label: 'Area'      },
    { key: 'pie',       label: 'Pie'       },
    { key: 'doughnut',  label: 'Ring'      },
    { key: 'scatter',   label: 'Scatter'   },
    { key: 'radar',     label: 'Radar'     },
  ];

  private readonly PALETTE = [
    '#6366f1', '#06b6d4', '#10b981', '#f59e0b',
    '#f43f5e', '#8b5cf6', '#22d3ee', '#84cc16',
    '#fb923c', '#ec4899', '#3b82f6', '#14b8a6',
  ];

  private readonly TEXT   = '#94a3b8';
  private readonly GRID   = 'rgba(255,255,255,0.06)';
  private readonly BORDER = '#1e1e2f';

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['chartData']?.currentValue) {
      this.activeType = (this.chartData?.type as ChartKind) || 'bar';
      if (this.chartCanvas) setTimeout(() => this.build(), 0);
    }
  }

  ngAfterViewInit(): void {
    this.activeType = (this.chartData?.type as ChartKind) || 'bar';
    setTimeout(() => this.build(), 0);
  }

  ngOnDestroy(): void { this.destroy(); }

  switchType(t: ChartKind): void {
    this.activeType = t;
    this.build();
  }

  // ─── Private ──────────────────────────────────────────────────────────────

  private destroy(): void {
    this.chart?.destroy();
    this.chart = null;
  }

  private build(): void {
    this.destroy();
    if (!this.chartCanvas || !this.chartData?.data?.length) return;
    const ctx = this.chartCanvas.nativeElement.getContext('2d');
    if (!ctx) return;

    const labels = this.chartData.data.map(d => d.name);
    const values = this.chartData.data.map(d => d.value);
    const t = this.activeType;

    let cfg: any;
    if (t === 'pie' || t === 'doughnut')         cfg = this.cfgPie(labels, values, t);
    else if (t === 'radar')                        cfg = this.cfgRadar(labels, values);
    else if (t === 'scatter')                      cfg = this.cfgScatter(labels, values);
    else if (t === 'line' || t === 'area')         cfg = this.cfgLine(ctx, labels, values, t === 'area');
    else if (t === 'histogram')                    cfg = this.cfgBar(labels, values, 'x');
    else                                           cfg = this.cfgBar(labels, values, 'y');

    this.chart = new Chart(ctx, cfg);
  }

  // ─── Bar / Histogram ──────────────────────────────────────────────────────

  private cfgBar(labels: string[], values: number[], axis: 'x' | 'y') {
    const bg = labels.map((_, i) => this.rgba(this.PALETTE[i % this.PALETTE.length], 0.8));
    const hover = labels.map((_, i) => this.rgba(this.PALETTE[i % this.PALETTE.length], 1));
    return {
      type: 'bar',
      data: { labels, datasets: [{ label: 'Value', data: values,
        backgroundColor: bg, hoverBackgroundColor: hover,
        borderColor: 'transparent', borderWidth: 0,
        borderRadius: 6, borderSkipped: false }] },
      options: {
        indexAxis: axis, responsive: true, maintainAspectRatio: false,
        animation: { duration: 550, easing: 'easeOutQuart' },
        plugins: { legend: { display: false }, tooltip: this.tip() },
        scales: { x: this.scale(), y: this.scale() },
      }
    };
  }

  // ─── Line / Area ──────────────────────────────────────────────────────────

  private cfgLine(ctx: CanvasRenderingContext2D, labels: string[], values: number[], fill: boolean) {
    const h = ctx.canvas.height || 270;
    let bg: any = 'transparent';
    if (fill) {
      const grad = ctx.createLinearGradient(0, 0, 0, h);
      grad.addColorStop(0, 'rgba(99,102,241,0.45)');
      grad.addColorStop(1, 'rgba(99,102,241,0.03)');
      bg = grad;
    }
    return {
      type: 'line',
      data: { labels, datasets: [{ label: 'Value', data: values,
        backgroundColor: bg, borderColor: '#6366f1', borderWidth: 2.5,
        fill, tension: 0.4,
        pointRadius: 4, pointHoverRadius: 7,
        pointBackgroundColor: '#6366f1',
        pointBorderColor: this.BORDER, pointBorderWidth: 2 }] },
      options: {
        responsive: true, maintainAspectRatio: false,
        animation: { duration: 600, easing: 'easeOutQuart' },
        plugins: { legend: { display: false }, tooltip: this.tip() },
        scales: { x: this.scale(), y: this.scale() },
      }
    };
  }

  // ─── Pie / Doughnut ───────────────────────────────────────────────────────

  private cfgPie(labels: string[], values: number[], type: 'pie' | 'doughnut') {
    return {
      type,
      data: { labels, datasets: [{ data: values,
        backgroundColor: this.PALETTE.map(c => this.rgba(c, 0.85)),
        borderColor: this.BORDER, borderWidth: 2, hoverOffset: 10 }] },
      options: {
        responsive: true, maintainAspectRatio: false,
        animation: { animateRotate: true, animateScale: true, duration: 700, easing: 'easeOutQuart' },
        cutout: type === 'doughnut' ? '58%' : undefined,
        plugins: {
          legend: {
            display: true, position: 'right',
            labels: { color: this.TEXT, boxWidth: 10, padding: 10,
              font: { size: 10, family: 'Inter, sans-serif' } }
          },
          tooltip: this.tip(),
        },
      }
    };
  }

  // ─── Scatter ──────────────────────────────────────────────────────────────

  private cfgScatter(labels: string[], values: number[]) {
    const pts = values.map((y, i) => ({ x: i + 1, y }));
    const ptColors = labels.map((_, i) => this.rgba(this.PALETTE[i % this.PALETTE.length], 0.8));
    return {
      type: 'scatter',
      data: { datasets: [{ label: 'Value', data: pts,
        backgroundColor: ptColors, borderColor: ptColors, borderWidth: 0,
        pointRadius: 8, pointHoverRadius: 11 }] },
      options: {
        responsive: true, maintainAspectRatio: false,
        animation: { duration: 600 },
        plugins: {
          legend: { display: false },
          tooltip: {
            ...this.tip(),
            callbacks: { label: (c: any) => `${labels[c.dataIndex] ?? c.dataIndex}: ${c.parsed.y}` }
          },
        },
        scales: { x: this.scale(), y: this.scale() },
      }
    };
  }

  // ─── Radar ────────────────────────────────────────────────────────────────

  private cfgRadar(labels: string[], values: number[]) {
    return {
      type: 'radar',
      data: { labels, datasets: [{ label: 'Value', data: values,
        backgroundColor: 'rgba(99,102,241,0.2)',
        borderColor: '#6366f1', borderWidth: 2.5,
        pointBackgroundColor: '#6366f1',
        pointBorderColor: this.BORDER, pointBorderWidth: 2,
        pointRadius: 4, pointHoverRadius: 7 }] },
      options: {
        responsive: true, maintainAspectRatio: false,
        animation: { duration: 700, easing: 'easeOutQuart' },
        plugins: { legend: { display: false }, tooltip: this.tip() },
        scales: {
          r: {
            grid: { color: this.GRID },
            angleLines: { color: this.GRID },
            pointLabels: { color: this.TEXT, font: { size: 9, family: 'Inter, sans-serif' } },
            ticks: { color: this.TEXT, font: { size: 8 }, backdropColor: 'transparent' },
          }
        },
      }
    };
  }

  // ─── Shared helpers ───────────────────────────────────────────────────────

  private tip() {
    return {
      backgroundColor: '#18181b', titleColor: '#fff', bodyColor: '#e4e4e7',
      borderColor: '#27272a', borderWidth: 1, padding: 10, cornerRadius: 8,
      bodyFont: { size: 11, family: 'Inter, sans-serif' },
      titleFont: { size: 11, family: 'Inter, sans-serif', weight: 'bold' as const },
    };
  }

  private scale() {
    return {
      grid: { color: this.GRID },
      ticks: { color: this.TEXT, font: { size: 9, family: 'Inter, sans-serif' } },
      border: { color: 'transparent' },
    };
  }

  private rgba(hex: string, a: number): string {
    const r = parseInt(hex.slice(1, 3), 16);
    const g = parseInt(hex.slice(3, 5), 16);
    const b = parseInt(hex.slice(5, 7), 16);
    return `rgba(${r},${g},${b},${a})`;
  }
}
