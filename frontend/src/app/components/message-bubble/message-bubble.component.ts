import { Component, Input, Output, EventEmitter, OnInit } from '@angular/core';
import { AnalyticsResult, ReportCatalogEntry } from '../../models/api.models';
import { ResultTableComponent } from '../result-table/result-table.component';
import { ChartViewerComponent } from '../chart-viewer/chart-viewer.component';

export interface Message {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  timestamp: Date;
  result?: AnalyticsResult;
  suggestions?: string[];
  isError?: boolean;
  intent?: string;
  reportCatalog?: ReportCatalogEntry[];
}

interface TextSegment {
  type: 'text' | 'bold' | 'code' | 'link';
  text: string;
  url?: string;
}

@Component({
  selector: 'app-message-bubble',
  standalone: true,
  imports: [ResultTableComponent, ChartViewerComponent],
  templateUrl: './message-bubble.component.html',
  styleUrls: ['./message-bubble.component.css']
})
export class MessageBubbleComponent implements OnInit {
  @Input({ required: true }) message!: Message;
  
  @Output() sendSuggestion = new EventEmitter<string>();
  @Output() export = new EventEmitter<{ format: 'pdf' | 'docx' | 'xlsx', messageId: string }>();

  activeTab: 'table' | 'chart' | 'sql' = 'table';
  showExport = false;
  catalogPage = 0;
  readonly PAGE_SIZE = 8;

  get catalogPagedReports(): ReportCatalogEntry[] {
    const catalog = this.message.reportCatalog;
    if (!catalog) return [];
    const start = this.catalogPage * this.PAGE_SIZE;
    return catalog.slice(start, start + this.PAGE_SIZE);
  }

  get catalogTotalPages(): number {
    return Math.ceil((this.message.reportCatalog?.length ?? 0) / this.PAGE_SIZE);
  }

  catalogNext(): void { if (this.catalogPage < this.catalogTotalPages - 1) this.catalogPage++; }
  catalogPrev(): void { if (this.catalogPage > 0) this.catalogPage--; }

  get hasResult(): boolean {
    return !!this.message.result;
  }

  get hasChart(): boolean {
    return !!this.message.result?.chart_data;
  }

  get hasSql(): boolean {
    return !!this.message.result?.duckdb_sql;
  }

  get timeString(): string {
    return new Date(this.message.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  }

  get messageLines(): string[] {
    return this.message.content ? this.message.content.split('\n') : [];
  }

  ngOnInit(): void {
    const isChartIntent = this.message.intent === 'chart' || 
                          this.message.result?.chart_type || 
                          this.message.result?.query_plan?.chartType;
    if (isChartIntent && this.hasChart) {
      this.activeTab = 'chart';
    } else {
      this.activeTab = 'table';
    }
  }

  parseLine(line: string): TextSegment[] {
    const parts = line.split(/(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\([^)]+\))/g);
    return parts.map(part => {
      if (part.startsWith('**') && part.endsWith('**')) {
        return { type: 'bold', text: part.slice(2, -2) };
      }
      if (part.startsWith('`') && part.endsWith('`')) {
        return { type: 'code', text: part.slice(1, -1) };
      }
      if (part.startsWith('[') && part.includes('](')) {
        const closeBracketIdx = part.indexOf('](');
        const linkText = part.slice(1, closeBracketIdx);
        const linkUrl = part.slice(closeBracketIdx + 2, -1);
        return { type: 'link', text: linkText, url: linkUrl };
      }
      return { type: 'text', text: part };
    });
  }

  setTab(tab: 'table' | 'chart' | 'sql'): void {
    this.activeTab = tab;
  }

  toggleExportDropdown(event: Event): void {
    event.stopPropagation();
    this.showExport = !this.showExport;
  }

  closeExportDropdown(): void {
    this.showExport = false;
  }

  triggerExport(format: 'pdf' | 'docx' | 'xlsx'): void {
    this.export.emit({ format, messageId: this.message.id });
    this.showExport = false;
  }

  onSendSuggestion(suggestion: string): void {
    this.sendSuggestion.emit(suggestion);
  }

  isReportSelect(suggestion: string): boolean {
    return suggestion.startsWith('Select Report');
  }

  cleanSuggestionText(suggestion: string): string {
    return suggestion.replace(/^Select Report\s+\d+\s*-\s*/, '');
  }
}
