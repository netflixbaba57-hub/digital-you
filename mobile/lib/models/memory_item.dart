class MemoryItem {
  const MemoryItem({required this.id, required this.category, required this.content, this.source, this.createdAt});

  factory MemoryItem.fromJson(Map<String, dynamic> json) {
    return MemoryItem(
      id: json['id'] as int,
      category: json['category'] as String? ?? 'personal',
      content: json['content'] as String,
      source: json['source'] as String?,
      createdAt: json['created_at'] as String?,
    );
  }

  final int id;
  final String category;
  final String content;
  final String? source;
  final String? createdAt;
}
