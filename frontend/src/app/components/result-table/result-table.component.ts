import { Component, Input, OnChanges, SimpleChanges, signal, computed } from '@angular/core';
import { AnalyticsResult } from '../../models/api.models';

@Component({
  selector: 'app-result-table',
  standalone: true,
  templateUrl: './result-table.component.html',
  styleUrls: ['./result-table.component.css']
})
export class ResultTableComponent implements OnChanges {
  @Input({ required: true }) result!: AnalyticsResult;
  @Input() pageSize = 10;

  // React-like state via Angular signals
  page = signal<number>(0);

  // Computed properties
  rows = computed(() => this.result?.rows || []);
  columns = computed(() => this.result?.columns || []);
  totalPages = computed(() => Math.ceil(this.rows().length / this.pageSize));
  
  pageRows = computed(() => {
    const p = this.page();
    const rows = this.rows();
    return rows.slice(p * this.pageSize, (p + 1) * this.pageSize);
  });

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['result']) {
      this.page.set(0); // Reset page on new results
    }
  }

  formatValue(val: unknown): string {
    if (val === null || val === undefined) return '—';
    if (typeof val === 'number') {
      if (Number.isInteger(val)) return val.toLocaleString();
      return parseFloat(val.toFixed(4)).toLocaleString(undefined, { maximumFractionDigits: 4 });
    }
    return String(val);
  }

  prevPage(): void {
    this.page.update(p => Math.max(0, p - 1));
  }

  nextPage(): void {
    this.page.update(p => Math.min(this.totalPages() - 1, p + 1));
  }
}
