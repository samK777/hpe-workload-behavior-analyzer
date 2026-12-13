import { Link } from 'react-router-dom';
import { Empty, PageHead } from '../components/ui';

export default function NotFound() {
  return (
    <>
      <PageHead title="Page not found" />
      <Empty>
        That page doesn't exist. <Link to="/">Back to the overview</Link>
      </Empty>
    </>
  );
}
