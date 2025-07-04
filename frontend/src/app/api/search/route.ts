import { NextResponse } from 'next/server';

interface SearchResult {
  id: string;
  text: string;
  start_time: number;
  end_time: number;
  speaker: string;
  file_name: string;
  score: number;
}

export async function GET(request: Request) {
  try {
    const { searchParams } = new URL(request.url);
    const query = searchParams.get('q');
    const limit = parseInt(searchParams.get('limit') || '10');

    if (!query) {
      return NextResponse.json(
        { success: false, error: 'Search query is required' },
        { status: 400 }
      );
    }

    // In a real application, this would call your backend search endpoint
    // For now, we'll return mock data limited by the requested limit
    const allMockResults: SearchResult[] = [
      {
        id: '1',
        text: 'This is a sample search result for the query.',
        start_time: 42.5,
        end_time: 47.2,
        speaker: 'Speaker 1',
        file_name: 'call_123.mp3',
        score: 0.95,
      },
      {
        id: '2',
        text: 'Another relevant result that matches your search criteria.',
        start_time: 125.7,
        end_time: 130.1,
        speaker: 'Speaker 2',
        file_name: 'call_123.mp3',
        score: 0.87,
      },
    ];

    // Simulate network delay
    await new Promise(resolve => setTimeout(resolve, 300));
    
    // Apply limit to results
    const limitedResults = allMockResults.slice(0, limit);

    return NextResponse.json({
      success: true,
      results: limitedResults,
      query,
      total_results: allMockResults.length,
    });
  } catch (error) {
    console.error('Search error:', error);
    return NextResponse.json(
      { success: false, error: 'Failed to perform search' },
      { status: 500 }
    );
  }
}
