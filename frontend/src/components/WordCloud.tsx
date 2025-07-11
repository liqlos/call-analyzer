import React, { useEffect, useRef, useState } from 'react';
import * as d3 from 'd3';
import cloud from 'd3-cloud';
import tippy from 'tippy.js';
import 'tippy.js/dist/tippy.css';
import 'tippy.js/animations/scale.css';

// English stop words (common words to filter out)
const englishStopWords = [
  // Articles
  'the', 'a', 'an',
  
  // Pronouns
  'i', 'me', 'my', 'mine', 'myself',
  'you', 'your', 'yours', 'yourself', 'yourselves',
  'he', 'him', 'his', 'himself',
  'she', 'her', 'hers', 'herself',
  'it', 'its', 'itself',
  'we', 'us', 'our', 'ours', 'ourselves',
  'they', 'them', 'their', 'theirs', 'themselves',
  'this', 'that', 'these', 'those',
  'who', 'whom', 'whose', 'which', 'what',
  'whatever', 'whoever', 'whomever', 'whichever',
  
  // Prepositions
  'about', 'above', 'across', 'after', 'against', 'along', 'amid', 'among',
  'around', 'at', 'before', 'behind', 'below', 'beneath', 'beside', 'between',
  'beyond', 'but', 'by', 'concerning', 'despite', 'down', 'during', 'except',
  'for', 'from', 'in', 'inside', 'into', 'like', 'near', 'of', 'off', 'on',
  'onto', 'out', 'outside', 'over', 'past', 'regarding', 'round', 'since',
  'through', 'throughout', 'till', 'to', 'toward', 'towards', 'under', 'underneath',
  'until', 'unto', 'up', 'upon', 'with', 'within', 'without',
  
  // Conjunctions
  'and', 'but', 'or', 'nor', 'so', 'yet', 'for', 'because', 'though',
  'although', 'even', 'while', 'where', 'whether', 'if', 'unless', 'since',
  'as', 'than', 'when',
  
  // Auxiliary verbs
  'am', 'is', 'are', 'was', 'were', 'be', 'been', 'being',
  'have', 'has', 'had', 'having',
  'do', 'does', 'did', 'doing',
  'can', 'could', 'shall', 'should', 'will', 'would', 'may', 'might', 'must',
  'ought',
  
  // Adverbs
  'here', 'there', 'now', 'then', 'today', 'tomorrow', 'yesterday',
  'always', 'never', 'sometimes', 'often', 'seldom', 'rarely',
  'very', 'quite', 'rather', 'somewhat', 'too', 'enough', 'just',
  'almost', 'nearly', 'hardly', 'scarcely', 'barely',
  'well', 'badly', 'fast', 'slow', 'quickly', 'slowly',
  'really', 'actually', 'basically', 'generally', 'simply', 'possibly', 'probably',
  
  // Common short words
  'all', 'any', 'both', 'each', 'few', 'many', 'more', 'most', 'much', 'no', 'not',
  'some', 'such', 'only', 'own', 'same', 'able', 'ever', 'once', 'also', 'else',
  'how', 'why', 'where', 'when', 'back', 'even', 'still', 'way', 'take', 'make',
  'know', 'need', 'see', 'want', 'call', 'come', 'find', 'give', 'hear', 'help',
  'keep', 'let', 'look', 'mean', 'put', 'seem', 'try', 'use', 'tell', 'ask',
  'feel', 'get', 'keep', 'set',
  
  // Numbers and time
  'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten',
  'first', 'second', 'third', 'fourth', 'fifth', 'last', 'next',
  'time', 'year', 'day', 'week', 'month', 'hour', 'minute', 'second', 'today',
  'yesterday', 'tomorrow', 'ago', 'date'
];

// Russian stop words (common words to filter out)
const russianStopWords = [
  // Pronouns and common articles
  'это', 'этот', 'эта', 'эти', 'того', 'тому', 'этому', 'тем', 'том',
  'его', 'ему', 'него', 'нему', 'ним', 'нём',
  'её', 'ей', 'неё', 'ней', 'нею',
  'вас', 'вам', 'вами',
  'нас', 'нам', 'нами',
  'их', 'им', 'ими', 'них', 'ними',
  'мой', 'моя', 'моё', 'мои', 'меня', 'мне', 'мною',
  'твой', 'твоя', 'твоё', 'твои', 'тебя', 'тебе', 'тобой', 'тобою',
  'наш', 'наша', 'наше', 'наши',
  'ваш', 'ваша', 'ваше', 'ваши',
  'свой', 'своя', 'своё', 'свои',
  'весь', 'вся', 'всё', 'все', 'всех', 'всем', 'всеми',
  'сам', 'сама', 'само', 'сами',
  'кто', 'что', 'кого', 'чего', 'кому', 'чему', 'кем', 'чем',
  'какой', 'какая', 'какое', 'какие',
  'чей', 'чья', 'чьё', 'чьи',
  'тот', 'та', 'то', 'те',
  'такой', 'такая', 'такое', 'такие',
  'столько',
  'который', 'которая', 'которое', 'которые',
  'сколько', 'несколько',
  
  // Prepositions
  'без', 'близ', 'в', 'во', 'вместо', 'вне', 'для', 'до', 'за', 'из', 'изо',
  'из-за', 'из-под', 'к', 'ко', 'кроме', 'между', 'на', 'над', 'о', 'об', 'обо', 
  'от', 'ото', 'перед', 'передо', 'по', 'под', 'подо', 'при', 'про', 'ради', 'с', 'со', 
  'сквозь', 'среди', 'у', 'через',
  
  // Conjunctions
  'и', 'а', 'но', 'да', 'или', 'либо', 'ни', 'как', 'что', 'чтобы', 'если', 'когда',
  'потому', 'поэтому', 'так', 'хотя', 'будто', 'словно',
  
  // Particles
  'бы', 'б', 'же', 'ли', 'ль', 'ведь', 'вот', 'даже', 'лишь', 'только', 'не', 'ни',
  'вон', 'вряд', 'вроде',
  
  // Common short verbs
  'быть', 'есть', 'был', 'была', 'было', 'были',
  'буду', 'будет', 'будем', 'будут',
  'мочь', 'могу', 'может', 'можем', 'могут',
  'хотеть', 'хочу', 'хочет', 'хотим', 'хотят',
  'надо', 'нужно',
  
  // Common adverbs
  'так', 'там', 'тут', 'здесь', 'сюда', 'туда', 'оттуда', 'отсюда',
  'тогда', 'когда', 'теперь', 'сейчас', 'всегда', 'иногда',
  'где', 'куда', 'везде', 'нигде', 'всюду', 'никуда',
  'много', 'мало', 'очень', 'весьма', 'почти', 'слишком',
  'ещё', 'уже', 'вдруг', 'опять', 'вновь',
  'внутри', 'снаружи', 'дома',
  
  // Common connector/filler words
  'например', 'итак', 'далее', 'впрочем', 'следовательно', 'короче', 'то есть', 'таким образом',
  'наконец', 'значит', 'вообще', 'собственно', 'просто'
];

interface WordCloudProps {
  searchResults: any[];
  minWordLength?: number;
  maxWords?: number;
}

interface Word {
  text: string;
  value: number;
  color?: string;
  size?: number;
  rotate?: number;
  x?: number;
  y?: number;
}

const WordCloud: React.FC<WordCloudProps> = ({ 
  searchResults, 
  minWordLength = 4, 
  maxWords = 30 
}) => {
  const containerRef = useRef<HTMLDivElement>(null);
  const [words, setWords] = useState<Word[]>([]);
  const [containerSize, setContainerSize] = useState({ width: 300, height: 400 });
  
  // Extract and count words from search results
  useEffect(() => {
    if (!searchResults || searchResults.length === 0) {
      setWords([]);
      return;
    }

    // Extract all text from search results
    const allText = searchResults.map(result => result.text || '').join(' ').toLowerCase();
    
    // Remove special characters and split into words, preserving Cyrillic characters
    const wordList = allText.replace(/[^\wа-яА-ЯёЁ\s]/gi, '').split(/\s+/);
    
    // Count word frequency (filtering by length and stop words)
    const wordCount: Record<string, number> = {};
    wordList.forEach(word => {
      if (word.length >= minWordLength && 
          !russianStopWords.includes(word) && 
          !englishStopWords.includes(word)) {
        wordCount[word] = (wordCount[word] || 0) + 1;
      }
    });
    
    // Convert to array and sort by frequency
    const sortedWords = Object.entries(wordCount)
      .map(([text, value]) => ({ text, value }))
      .sort((a, b) => b.value - a.value)
      .slice(0, maxWords);

    // Generate colors based on frequency
    const colors = [
      '#1f77b4', '#ff7f0e', '#2ca02c', '#d62728', '#9467bd', 
      '#8c564b', '#e377c2', '#7f7f7f', '#bcbd22', '#17becf'
    ];
    
    // Assign colors and sizes
    const formattedWords = sortedWords.map((word, i) => ({
      ...word,
      color: colors[i % colors.length],
      size: 10 + Math.sqrt(word.value) * 5, // Scale size based on frequency
      rotate: Math.random() > 0.5 ? 0 : 90 * (Math.random() > 0.5 ? 1 : -1),
    }));
    
    setWords(formattedWords);
  }, [searchResults, minWordLength, maxWords]);

  // Render the word cloud
  useEffect(() => {
    if (!containerRef.current || words.length === 0) return;

    // Clear previous content
    if (containerRef.current) {
      d3.select(containerRef.current).selectAll("*").remove();
    }

    // Get container dimensions
    const containerWidth = containerRef.current.clientWidth || containerSize.width;
    const containerHeight = containerRef.current.clientHeight || containerSize.height;
    setContainerSize({ width: containerWidth, height: containerHeight });

    // Create layout
    // @ts-ignore - d3-cloud types are not properly defined
    const layout = cloud()
      .size([containerWidth, containerHeight])
      .words(words)
      .padding(5)
      // @ts-ignore - type mismatch between our Word interface and d3-cloud's internal types
      .rotate((d) => d.rotate || 0) 
      // @ts-ignore - type mismatch between our Word interface and d3-cloud's internal types
      .fontSize((d) => d.size || 12)
      .on("end", draw);

    // Start layout
    layout.start();

    // Draw function
    function draw(words: Word[]) {
      if (!containerRef.current) return;
      
      const svg = d3.select(containerRef.current)
        .append("svg")
        .attr("width", containerWidth)
        .attr("height", containerHeight)
        .append("g")
        .attr("transform", `translate(${containerWidth / 2},${containerHeight / 2})`);

      const wordElements = svg.selectAll("text")
        .data(words)
        .enter()
        .append("text")
        // @ts-ignore - d3 typing issues with style
        .style("font-size", (d) => `${d.size}px`)
        // @ts-ignore - d3 typing issues with style
        .style("fill", (d) => d.color)
        .attr("text-anchor", "middle")
        // @ts-ignore - d3 typing issues with attr
        .attr("transform", (d) => `translate(${d.x || 0},${d.y || 0})rotate(${d.rotate || 0})`)
        // @ts-ignore - d3 typing issues with text
        .text((d) => d.text)
        .style("cursor", "pointer")
        .style("transition", "all 0.3s ease")
        .on("mouseover", function(this: any) {
          d3.select(this)
            .transition()
            .duration(300)
            // @ts-ignore - d3 typing issues with style
            .style("font-size", (d) => `${(d.size || 12) * 1.3}px`)
            .style("font-weight", "bold");
        })
        .on("mouseout", function(this: any) {
          d3.select(this)
            .transition()
            .duration(300)
            // @ts-ignore - d3 typing issues with style
            .style("font-size", (d) => `${d.size}px`)
            .style("font-weight", "normal");
        });

      // Add tooltips with count information
      wordElements.each(function(this: any, d: Word) {
        tippy(this, {
          content: `"${d.text}": appeared ${d.value} times`,
          animation: 'scale',
          arrow: true,
          placement: 'top',
        });
      });
    }
  }, [words, containerSize.width, containerSize.height]);

  // Handle resize
  useEffect(() => {
    const handleResize = () => {
      if (containerRef.current) {
        setContainerSize({
          width: containerRef.current.clientWidth,
          height: containerRef.current.clientHeight
        });
      }
    };

    window.addEventListener('resize', handleResize);
    return () => window.removeEventListener('resize', handleResize);
  }, []);

  return (
    <div className="word-cloud-container h-full w-full flex flex-col">
      <h3 className="text-lg font-semibold mb-2 text-gray-700">Word Frequency Cloud</h3>
      <div 
        ref={containerRef} 
        className="flex-1 bg-white rounded-lg shadow p-4 min-h-[300px]"
        style={{ minHeight: '300px' }}
      >
        {words.length === 0 && (
          <div className="h-full flex items-center justify-center text-gray-400">
            No data available for word cloud
          </div>
        )}
      </div>
    </div>
  );
};

export default WordCloud;
