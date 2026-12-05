import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
import main
import document_text


class GenerationTests(unittest.TestCase):
    def test_chroma_replacement_and_json_with_real_storage(self):
        import chromadb
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
            client = chromadb.EphemeralClient()
            target = 'test_' + main.uuid4().hex
            client.create_collection(target).add(ids=['old'], documents=['old'], embeddings=[[0.0, 1.0]])
            record = {'id': 'new', 'text': 'new text', 'source': 'test.txt', 'chunk_idx': 0, 'embedding': [1.0, 0.0]}
            with patch.object(main, 'get_chroma_client', return_value=client), patch.object(main, 'JSON_DB_DIR', Path(directory)):
                main._publish_chroma(target, [record])
                main._publish_json(target, [record])
                self.assertEqual(client.get_collection(target).get()['ids'], ['new'])
                self.assertEqual(json.loads(main.json_db_path(target).read_text())['total_chunks'], 1)
            client.delete_collection(target)

    def test_ocr_paragraphs_have_bounded_chunks(self):
        words = [str(i) for i in range(1000)]
        chunks = main.chunk_text(' '.join(words))
        self.assertTrue(all(len(c.split()) <= 300 for c in chunks))
        self.assertEqual(chunks[1].split()[:30], words[270:300])
        self.assertEqual(chunks[-1].split()[-1], '999')

    def test_mixed_pdf_ocr_only_scanned_pages_and_releases_images(self):
        reader = Mock(pages=[Mock(), Mock(), Mock()])
        for page, text in zip(reader.pages, ['native text', '', 'last text']):
            page.extract_text.return_value = text
        ocr = Mock()
        ocr.image_to_string.return_value = 'scanned text'
        image = Mock()
        with patch('pypdf.PdfReader', return_value=reader), \
                patch.object(document_text, 'require_ocr', return_value=ocr), \
                patch.object(document_text.shutil, 'which', return_value='/bin/tool'), \
                patch('pdf2image.convert_from_path', return_value=[image]) as render:
            result = document_text.pdf_text(Path('mixed.pdf'))
        self.assertEqual(result['text'], 'native text\n\nscanned text\n\nlast text')
        self.assertTrue(result['ocr'])
        self.assertEqual(render.call_args.kwargs['first_page'], 2)
        self.assertEqual(render.call_args.kwargs['last_page'], 2)
        image.close.assert_called_once()

    def test_generation_failure_returns_reason_and_preserves_existing_json(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'history').mkdir()
            (root / 'history' / 'book.txt').write_text('text')
            old = root / 'history.json'
            old.write_text('{"old": true}')
            with patch.object(main, 'DATA_DIR', root), patch.object(main, 'JSON_DB_DIR', root), \
                    patch.object(main, '_file_info', side_effect=RuntimeError('Tesseract introuvable')), \
                    patch.object(main, '_publish_chroma') as publish:
                response = TestClient(main.app).post('/generate-vector-db', data={'domain': 'history', 'db_format': 'both'})
            self.assertEqual(response.status_code, 400)
            self.assertIn('Tesseract introuvable', response.json()['detail'])
            self.assertEqual(json.loads(old.read_text()), {'old': True})
            publish.assert_not_called()
            self.assertFalse(main.generation_lock.locked())

    def test_concurrent_generation_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'history').mkdir()
            (root / 'history' / 'book.txt').write_text('text')
            main.generation_lock.acquire()
            try:
                with patch.object(main, 'DATA_DIR', root):
                    response = TestClient(main.app).post('/generate-vector-db', data={'domain': 'history'})
                self.assertEqual(response.status_code, 409)
            finally:
                main.generation_lock.release()

    def test_json_write_failure_preserves_previous_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'history.json'
            path.write_text('old')
            with patch.object(main, 'JSON_DB_DIR', root), patch.object(main.os, 'replace', side_effect=OSError('disk error')):
                with self.assertRaises(OSError):
                    main._publish_json('history', [])
            self.assertEqual(path.read_text(), 'old')
            self.assertEqual(list(root.glob('*.tmp')), [])

    def test_chroma_insertion_failure_preserves_previous_collection(self):
        client = Mock()
        stage = Mock()
        client.create_collection.return_value = stage
        client.get_max_batch_size.return_value = 100
        client.list_collections.return_value = ['history']
        stage.add.side_effect = RuntimeError('index failed')
        record = {'id': '1', 'text': 'sample', 'source': 'test.txt', 'chunk_idx': 0, 'embedding': [1.0, 0.0]}
        with patch.object(main, 'get_chroma_client', return_value=client):
            with self.assertRaises(RuntimeError):
                main._publish_chroma('history', [record])
        client.get_collection.assert_not_called()
        client.delete_collection.assert_not_called()


if __name__ == '__main__':
    unittest.main()
