import { Component, Input, Output, EventEmitter } from '@angular/core';
import { NavigationNode } from '../../models/api.models';

@Component({
  selector: 'app-nav-node',
  standalone: true,
  imports: [NavNodeComponent],
  templateUrl: './nav-node.component.html',
  styleUrls: ['./nav-node.component.css']
})
export class NavNodeComponent {
  @Input({ required: true }) node!: NavigationNode;
  @Input() depth = 0;
  @Input() selectedReportId: string | null = null;
  @Input() searchQuery = '';
  @Input() isReportLoading = false;
  @Input() loadingReportId: string | null = null;

  @Output() selectReport = new EventEmitter<{ id: string, name: string, ancestors: string[] }>();

  open = false;

  constructor() {
    // Open domain nodes by default (depth 0)
    if (this.depth === 0) {
      this.open = true;
    }
  }

  get isReport(): boolean {
    return this.node.type === 'REPORT' || !this.node.children?.length;
  }

  get isSelected(): boolean {
    return this.node.id === this.selectedReportId;
  }

  get isThisLoading(): boolean {
    return this.isReportLoading && this.loadingReportId === this.node.id;
  }

  get matchesSearch(): boolean {
    if (!this.searchQuery) return true;
    
    const query = this.searchQuery.toLowerCase();
    const nameMatch = this.node.name.toLowerCase().includes(query);
    const idMatch = this.node.id.toLowerCase().includes(query);
    
    if (nameMatch || idMatch) return true;

    // Check if any recursive children match
    const hasMatchingChild = (node: NavigationNode): boolean => {
      if (node.name.toLowerCase().includes(query) || node.id.toLowerCase().includes(query)) return true;
      if (node.children) {
        return node.children.some(c => hasMatchingChild(c));
      }
      return false;
    };

    return this.node.children ? this.node.children.some(c => hasMatchingChild(c)) : false;
  }

  toggleOpen(): void {
    this.open = !this.open;
  }

  onSelectReport(id: string, name: string): void {
    this.selectReport.emit({ id, name, ancestors: [] });
  }

  // Bubble up recursive selection
  onChildSelectReport(event: { id: string, name: string, ancestors: string[] }): void {
    this.selectReport.emit({
      id: event.id,
      name: event.name,
      ancestors: [this.node.name, ...event.ancestors]
    });
  }
}
