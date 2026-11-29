import { DocumentsPanel } from '../../components/DocumentsPanel';

export default function DocumentsPage() {
  return (
    <>
      <header className="page-intro">
        <h1>Documents</h1>
        <p>
          Add a policy file or a public link. It is queued, parsed, chunked, and
          embedded. Every upload stays searchable and is stamped with its upload
          time. When documents disagree, answers follow the most recent upload.
        </p>
      </header>
      <DocumentsPanel />
    </>
  );
}