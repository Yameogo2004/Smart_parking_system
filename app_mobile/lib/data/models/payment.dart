class Payment {
  final int id;
  final double montant;
  final String statut;
  final String? paymentMethod;

  Payment({
    required this.id,
    required this.montant,
    required this.statut,
    this.paymentMethod,
  });

  factory Payment.fromJson(Map<String, dynamic> json) {
    return Payment(
      id: _toInt(json['id']),
      montant: _toDouble(json['montant']),
      statut: json['statut']?.toString() ?? '',
      paymentMethod: json['payment_method']?.toString(),
    );
  }

  static int _toInt(dynamic value) {
    if (value is int) return value;
    if (value is double) return value.toInt();
    return int.tryParse(value?.toString() ?? '') ?? 0;
  }

  static double _toDouble(dynamic value) {
    if (value is double) return value;
    if (value is int) return value.toDouble();
    return double.tryParse(value?.toString() ?? '') ?? 0.0;
  }
}
