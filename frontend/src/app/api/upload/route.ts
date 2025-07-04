import { NextResponse } from 'next/server';
import { writeFile } from 'fs/promises';
import { join } from 'path';
import { existsSync, mkdirSync } from 'fs';

export async function POST(request: Request) {
  try {
    const formData = await request.formData();
    const files = formData.getAll('files') as File[];
    const uploadDir = join(process.cwd(), 'uploads');

    // Create uploads directory if it doesn't exist
    if (!existsSync(uploadDir)) {
      mkdirSync(uploadDir, { recursive: true });
    }

    const results = await Promise.all(
      files.map(async (file) => {
        try {
          const bytes = await file.arrayBuffer();
          const buffer = Buffer.from(bytes);
          
          // Save file to uploads directory
          const filePath = join(uploadDir, file.name);
          await writeFile(filePath, buffer);

          return {
            filename: file.name,
            savedPath: filePath,
            status: 'success' as const,
          };
        } catch (error) {
          console.error(`Error processing file ${file.name}:`, error);
          return {
            filename: file.name,
            savedPath: '',
            status: 'error' as const,
            error: 'Failed to process file',
          };
        }
      })
    );

    return NextResponse.json({
      success: true,
      processed_files: results,
      message: `Successfully processed ${results.filter(r => r.status === 'success').length} of ${files.length} files`,
    });
  } catch (error) {
    console.error('Upload error:', error);
    return NextResponse.json(
      { success: false, error: 'Failed to process upload' },
      { status: 500 }
    );
  }
}
