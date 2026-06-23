import { Component, Input, Output, EventEmitter, OnChanges, SimpleChanges } from '@angular/core';

@Component({
  selector: 'app-export-modal',
  standalone: true,
  templateUrl: './export-modal.component.html',
  styleUrls: ['./export-modal.component.css']
})
export class ExportModalComponent implements OnChanges {
  @Input() isOpen = false;
  @Input() messages: any[] = [];
  @Input() isExporting = false;
  
  @Output() close = new EventEmitter<void>();
  @Output() confirm = new EventEmitter<{ format: 'pdf' | 'docx' | 'xlsx', selectedIndices: number[] }>();

  exportFormat: 'pdf' | 'docx' | 'xlsx' = 'pdf';
  selectedExportIndices = new Set<number>();

  get exportableMessages() {
    return this.messages.filter(m => m.role === 'assistant' && m.result);
  }

  get allSelected() {
    return this.selectedExportIndices.size === this.exportableMessages.length && this.exportableMessages.length > 0;
  }

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['isOpen'] && this.isOpen) {
      // Auto-select all by default when opening
      this.selectedExportIndices = new Set(this.exportableMessages.map((_, i) => i));
    }
  }

  toggleSelectAll(): void {
    if (this.allSelected) {
      this.selectedExportIndices.clear();
    } else {
      this.selectedExportIndices = new Set(this.exportableMessages.map((_, i) => i));
    }
  }

  toggleItem(index: number): void {
    if (this.selectedExportIndices.has(index)) {
      this.selectedExportIndices.delete(index);
    } else {
      this.selectedExportIndices.add(index);
    }
  }

  changeFormat(format: 'pdf' | 'docx' | 'xlsx'): void {
    this.exportFormat = format;
  }

  getQueryLabel(msg: any, idx: number): string {
    const msgIdx = this.messages.indexOf(msg);
    const prevUser = msgIdx > 0 ? this.messages[msgIdx - 1] : null;
    return prevUser?.role === 'user' ? prevUser.content.slice(0, 80) : `Query ${idx + 1}`;
  }

  onCancel(): void {
    this.close.emit();
  }

  onExport(): void {
    if (this.selectedExportIndices.size === 0) return;
    this.confirm.emit({
      format: this.exportFormat,
      selectedIndices: Array.from(this.selectedExportIndices)
    });
  }
}
